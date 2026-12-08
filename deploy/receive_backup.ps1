#Requires -Version 7.0

[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidatePattern('^[a-z0-9_][a-z0-9_.-]*@[a-zA-Z0-9][a-zA-Z0-9.-]*$')]
    [string]$Server,

    [Parameter(Mandatory)]
    [string]$SshKey,

    [ValidatePattern('^/[a-zA-Z0-9._-]+(?:/[a-zA-Z0-9._-]+)*$')]
    [string]$RemoteHome = '/srv/drom/ops',

    [Parameter(Mandatory)]
    [ValidatePattern('^drom-\d{8}T\d{6}Z-[0-9a-f]{12}$')]
    [string]$BundleId,

    [Parameter(Mandatory)]
    [ValidatePattern('^[0-9a-f]{64}$')]
    [string]$ExpectManifest,

    [Parameter(Mandatory)]
    [string]$Offsite,

    [Parameter(Mandatory)]
    [string]$Identity,

    [string]$Python = 'python.exe'
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if ($RemoteHome.Split('/') -contains '.' -or $RemoteHome.Split('/') -contains '..') {
    throw 'RemoteHome must be a canonical path to the D5 operator directory.'
}

$root = Get-Item -LiteralPath $Offsite
if (-not $root.PSIsContainer -or ($root.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
    throw 'Offsite must be an existing private local directory.'
}
$rootPath = $root.FullName
$identityPath = (Get-Item -LiteralPath $Identity).FullName
$keyPath = (Get-Item -LiteralPath $SshKey).FullName
$ssh = (Get-Command ssh.exe -CommandType Application).Source
$backupScript = Join-Path $PSScriptRoot 'backup.py'
$remoteBundle = "$RemoteHome/backups/$BundleId"
$stageRoot = $null
$timer = [Diagnostics.Stopwatch]::StartNew()
$lock = [IO.File]::Open((Join-Path $rootPath '.receive.lock'), 'OpenOrCreate', 'ReadWrite', 'None')

function Receive-File([string]$Name, [string]$Destination) {
    $start = [Diagnostics.ProcessStartInfo]::new($ssh)
    $start.UseShellExecute = $false
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    foreach ($argument in @('-n','-T','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes',
        '-o','UpdateHostKeys=no','-o','ConnectTimeout=10','-o','ServerAliveInterval=15',
        '-o','ServerAliveCountMax=2','-o','IdentitiesOnly=yes','-o','HostKeyAlgorithms=ssh-ed25519',
        '-i',$keyPath,$Server,"sudo -n /usr/bin/cat -- $remoteBundle/$Name")) {
        $start.ArgumentList.Add($argument)
    }
    $process = [Diagnostics.Process]::Start($start)
    try {
        $stderr = $process.StandardError.ReadToEndAsync()
        $file = [IO.File]::Open($Destination, 'CreateNew', 'Write', 'None')
        try {
            $process.StandardOutput.BaseStream.CopyTo($file)
            $file.Flush($true)
        } finally {
            $file.Dispose()
        }
        $process.WaitForExit()
        if ($process.ExitCode -ne 0) { throw "SSH read failed for $Name. $($stderr.GetAwaiter().GetResult().Trim())" }
    } finally {
        if (-not $process.HasExited) { $process.Kill(); $process.WaitForExit() }
        $process.Dispose()
    }
}

try {
    $bundle = Join-Path $rootPath $BundleId
    $received = -not (Test-Path -LiteralPath $bundle)
    $verifyPath = $bundle
    if ($received) {
        $stageRoot = Join-Path $rootPath ('.incoming-' + [guid]::NewGuid().ToString('N'))
        $verifyPath = Join-Path $stageRoot $BundleId
        [void][IO.Directory]::CreateDirectory($verifyPath)
        $manifestPath = Join-Path $verifyPath 'manifest.json'
        Receive-File 'manifest.json' $manifestPath
        if ((Get-FileHash -LiteralPath $manifestPath -Algorithm SHA256).Hash -ne $ExpectManifest) {
            throw 'Manifest SHA-256 differs from the trusted backup record.'
        }
        Receive-File 'postgres.dump.age' (Join-Path $verifyPath 'postgres.dump.age')
    }

    $verifiedJson = & $Python $backupScript verify $verifyPath --expect-manifest $ExpectManifest --identity $identityPath
    if ($LASTEXITCODE -ne 0) { throw 'D5 verification failed. Receipt was not updated.' }
    $verified = $verifiedJson | ConvertFrom-Json
    if ($verified.id -ne $BundleId -or $verified.manifest_sha256 -ne $ExpectManifest -or -not $verified.decrypted) {
        throw 'D5 verification result does not match the requested backup.'
    }
    $manifestPath = Join-Path $verifyPath 'manifest.json'
    $manifest = Get-Content -Raw -LiteralPath $manifestPath | ConvertFrom-Json
    if ($received) { [IO.Directory]::Move($verifyPath, $bundle) }
    $timer.Stop()

    $receipt = [ordered]@{
        id = $verified.id
        manifest_sha256 = $verified.manifest_sha256
        archive_sha256 = $verified.sha256
        backup_started_at = ([DateTimeOffset]$manifest.started_at).ToUniversalTime().ToString('o')
        verified_at = [DateTimeOffset]::UtcNow.ToString('o')
        bytes = $verified.bytes
        decrypted = $true
        method = 'ssh_pull'
        seconds = [math]::Round($timer.Elapsed.TotalSeconds, 3)
    }
    $receiptPath = Join-Path $rootPath 'last-received.json'
    $latest = if (Test-Path -LiteralPath $receiptPath) {
        Get-Content -Raw -LiteralPath $receiptPath | ConvertFrom-Json
    }
    if ($null -eq $latest -or [DateTimeOffset]$latest.backup_started_at -le [DateTimeOffset]$receipt.backup_started_at) {
        $temporaryReceipt = Join-Path $rootPath ('.receipt-' + [guid]::NewGuid().ToString('N'))
        try {
            [IO.File]::WriteAllText($temporaryReceipt, ($receipt | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
            [IO.File]::Move($temporaryReceipt, $receiptPath, $true)
        } finally {
            [IO.File]::Delete($temporaryReceipt)
        }
    }
    [pscustomobject]$receipt
} finally {
    if ($null -ne $stageRoot -and [IO.Directory]::Exists($stageRoot)) {
        $stagedBundle = Join-Path $stageRoot $BundleId
        if ([IO.Directory]::Exists($stagedBundle)) {
            foreach ($name in 'manifest.json','postgres.dump.age') {
                [IO.File]::Delete((Join-Path $stagedBundle $name))
            }
            [IO.Directory]::Delete($stagedBundle)
        }
        [IO.Directory]::Delete($stageRoot)
    }
    $lock.Dispose()
}
