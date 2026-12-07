#!/bin/sh
# Host checks work before the Compose release exists.
set -eu
umask 077

ops=/srv/drom/ops
release=/srv/drom/current

free -m
swapon --show
df -BM /
vmstat 1 3
journalctl --disk-usage
docker system df
docker ps --format '{{.Names}} {{.Status}}'
systemctl --failed --no-pager
systemctl is-active ssh.service drom-firewall.service docker.service certbot.timer
systemctl list-timers --all certbot.timer --no-pager

openssl x509 -in "$ops/tls/fullchain.pem" -noout -dates -issuer
if ! openssl x509 -in "$ops/tls/fullchain.pem" -checkend 1209600 -noout >/dev/null; then
    printf '%s\n' 'tls_status=expires_within_14_days'
fi

if [ ! -e "$release" ] && [ ! -L "$release" ]; then
    printf '%s\n' 'deployment_status=pending'
    exit 0
fi

if [ ! -f "$release/deploy/diagnostics.py" ] || [ ! -f "$ops/compose.env" ]; then
    printf '%s\n' 'deployment_status=configuration_incomplete' >&2
    exit 1
fi

printf '%s\n' 'deployment_status=collecting_compose'
exec flock -n "$ops/diagnostics/collector.lock" \
    python3 "$release/deploy/diagnostics.py" -p drom-production \
        --env-file "$ops/compose.env" --state-dir "$ops/diagnostics" \
        --backup-state "$ops/backup-status.json" "$@"
