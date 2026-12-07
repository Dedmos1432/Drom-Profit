#!/bin/bash
set -euo pipefail
umask 077

case "${1:-}" in
  on|off) mode=$1 ;;
  *) printf 'Usage: %s on|off\n' "$0" >&2; exit 2 ;;
esac
test "$#" = 1

ops=/srv/drom/ops
env_file=$ops/compose.env
cd /srv/drom/current
exec 9>"$ops/release.lock"
flock -n 9 || { printf 'Release operation in progress\n' >&2; exit 1; }

compose() {
  docker compose -p drom-production --env-file "$env_file" \
    -f deploy/compose.yaml -f deploy/compose.production-edge.yaml \
    -f deploy/compose.approved-listings.yaml -f deploy/compose.production-listings.yaml "$@"
}
running_mode() {
  docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' drom-production-nginx-1 |
    sed -n 's/^DROM_NGINX_PUBLIC_ACCESS=//p'
}
nginx_healthy() {
  test "$(docker inspect --format '{{.State.Health.Status}}' drom-production-nginx-1)" = healthy
}
recreate_edge() {
  compose up -d --no-deps --no-build --pull never --force-recreate --wait --wait-timeout 60 nginx &&
    compose exec -T --interactive=false nginx nginx -t
}

current=$(sed -n 's/^DROM_PROD_PUBLIC_ACCESS=//p' "$env_file")
case "$current" in on|off) ;; *) printf 'Unexpected public-access setting\n' >&2; exit 1 ;; esac
if [[ $current == "$mode" && $(running_mode) == "$mode" ]] && nginx_healthy; then
  printf 'Public access is already %s\n' "$mode"
  exit 0
fi

stage=$(mktemp -d "$ops/.public-access.XXXXXX")
trap 'rm -f -- "$stage/previous" "$stage/candidate"; rmdir -- "$stage"' EXIT
cp -p -- "$env_file" "$stage/previous"
sed "s/^DROM_PROD_PUBLIC_ACCESS=.*/DROM_PROD_PUBLIC_ACCESS=$mode/" "$env_file" >"$stage/candidate"
chmod --reference="$env_file" "$stage/candidate"
docker compose -p drom-production --env-file "$stage/candidate" \
  -f deploy/compose.yaml -f deploy/compose.production-edge.yaml \
  -f deploy/compose.approved-listings.yaml -f deploy/compose.production-listings.yaml config --quiet
mv -Tf -- "$stage/candidate" "$env_file"

if recreate_edge && [[ $(running_mode) == "$mode" ]]; then
  printf 'Public access set to %s\n' "$mode"
elif [[ $mode == on && $current == off ]]; then
  mv -Tf -- "$stage/previous" "$env_file"
  recreate_edge || compose stop --timeout 10 nginx
  exit 1
else
  # A failed transition must never keep an unverified edge reachable.
  compose stop --timeout 10 nginx
  exit 1
fi
