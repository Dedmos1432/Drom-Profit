#!/bin/bash
set -euo pipefail
umask 077
export PATH=/usr/local/bin:/usr/bin:/bin
ops=/srv/drom/ops
release=$(readlink -f /srv/drom/current)
sha=$(cat "$ops/release.sha")
version=$(cat "$ops/release.version")
[[ $sha =~ ^[0-9a-f]{40}$ && $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]
[[ $release == "/srv/drom/releases/v$version-${sha:0:12}" ]]
stage=$(mktemp "$ops/.last-backup.XXXXXX")
trap 'rm -f -- "$stage"' EXIT
cd "$release"
/usr/bin/python3 deploy/backup.py --home "$ops" -p drom-production --env-file "$ops/compose.env" \
  -f "$release/deploy/compose.yaml" -f "$release/deploy/compose.production-edge.yaml" \
  -f "$release/deploy/compose.approved-listings.yaml" -f "$release/deploy/compose.production-listings.yaml" backup \
  --git-sha "$sha" --version "$version" --recipient "$(cat "$ops/backup-recipient.txt")" >"$stage"
[[ $(readlink -f /srv/drom/current) == "$release" && $(cat "$ops/release.sha") == "$sha" && $(cat "$ops/release.version") == "$version" ]]
mv -Tf -- "$stage" "$ops/last-backup.json"
