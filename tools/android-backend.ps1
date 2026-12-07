param(
    [Parameter(Mandatory)][ValidateSet('r3','r4')][string] $Candidate,
    [Parameter(Mandatory)][ValidateSet('build','up','status','down')][string] $Action,
    [Parameter(Mandatory)][string] $Repository,
    [string] $StateRoot = "$env:LOCALAPPDATA/DromProfit/android-backend",
    [switch] $Analytics
)
$ErrorActionPreference = 'Stop'
if ($Analytics -and ($Candidate -ne 'r4' -or $Action -ne 'up')) { throw 'Analytics is available on R4 up only.' }
$repository = (Resolve-Path -LiteralPath $Repository).Path
$sha = if ($Candidate -eq 'r3') { '22182126169b00c3da35146241595dcb2f5d4515' } else { '3fe201bf4fa746571109b00e2bb86196043a02be' }
if ((git -C $repository rev-parse HEAD) -ne $sha) { throw 'Unexpected Backend candidate SHA.' }
if ($Action -eq 'build' -and (git -C $repository status --porcelain)) { throw 'Build from a clean candidate worktree.' }
$project = "drom-android-$Candidate"
$state = ([IO.Path]::GetFullPath((Join-Path $StateRoot $Candidate))).Replace('\','/')
$port = if ($Candidate -eq 'r3') { 28449 } else { 28459 }
$network = if ($Candidate -eq 'r3') { '10.231.213' } else { '10.231.214' }
$envFile = "$state/compose.env"
$override = "$state/networks.yaml"
$backend = "$project-backend:$($sha.Substring(0,12))"
$web = "$project-web:$($sha.Substring(0,12))"
$compose = @('compose','-p',$project,'--env-file',$envFile,'-f','deploy/compose.yaml','-f',$override)
function Invoke-Docker {
    & docker @args
    if ($LASTEXITCODE) { throw "Docker returned $LASTEXITCODE." }
}
Push-Location -LiteralPath $repository
try {
    if ($Action -eq 'build') {
        Invoke-Docker build --platform linux/amd64 --build-context release_shared=shared --build-arg REQUIREMENTS_FILE=requirements-production.txt --target production -t $backend -f backend/Dockerfile backend
        Invoke-Docker build --platform linux/amd64 -t $web -f deploy/Dockerfile.web .
        return
    }
    if ($Action -eq 'up') {
        if (-not (Test-Path -LiteralPath $envFile)) {
            $bash = Join-Path $env:ProgramFiles 'Git/bin/bash.exe'
            $env:MSYS_NO_PATHCONV = '1'
            & $bash deploy/prepare-demo.sh showcase $state
            if ($LASTEXITCODE) { throw 'Local credential and TLS setup failed.' }
        }
        $settings = @{
            DROM_PROD_BACKEND_IMAGE = $backend
            DROM_PROD_WEB_IMAGE = $web
            DROM_PROD_HTTP_PORT = $port - 1
            DROM_PROD_HTTPS_PORT = $port
            DROM_PROD_APP_SUBNET = "$network.0/27"
            DROM_PROD_APP_IP_RANGE = "$network.16/28"
            DROM_PROD_NGINX_APP_IP = "$network.2"
            DROM_PROD_IMPORT_MODE = 'showcase'
            DROM_LISTINGS_ACCESS_APPROVED = 'no'
            DROM_ANALYTICS_ENABLED = $(if ($Analytics) { 'yes' } else { 'no' })
        }
        foreach ($name in $settings.Keys) {
            if (Test-Path "Env:$name") { throw "Unset the inherited variable $name for this closed stack." }
        }
        Invoke-Docker image inspect --format '{{.Id}}' $backend $web
        $lines = @(Get-Content -LiteralPath $envFile | Where-Object { -not $settings.ContainsKey(($_ -split '=', 2)[0]) })
        $lines += @($settings.Keys | Sort-Object | ForEach-Object { "$_=$($settings[$_])" })
        [IO.File]::WriteAllLines($envFile, [string[]]$lines)
        if (-not (Test-Path -LiteralPath $override)) {
            $yaml = @"
networks:
  edge:
    ipam:
      config:
        - subnet: $network.32/28
  database:
    ipam:
      config:
        - subnet: $network.48/28
  cache:
    ipam:
      config:
        - subnet: $network.64/28
"@
            [IO.File]::WriteAllText($override, $yaml + [Environment]::NewLine)
        }
        Invoke-Docker @compose up -d --no-build --pull missing --wait --wait-timeout 120 nginx redis
        "https://drom-profit.ru:$port"
        return
    }
    if (-not (Test-Path -LiteralPath $envFile)) { throw 'Prepare the stack with up first.' }
    if ($Action -eq 'status') {
        Invoke-Docker @compose ps -a
        return
    }
    Invoke-Docker @compose down
} finally {
    Pop-Location
}
