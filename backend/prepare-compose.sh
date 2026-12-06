#!/bin/sh
# Generate independent credentials for one Compose project.
set -eu

case "${1:-}" in
    dev|prod) redis_host=redis ;;
    test) redis_host=redis-test ;;
    *) echo "Usage: sh prepare-compose.sh {dev|test|prod} DIRECTORY" >&2; exit 2 ;;
esac
test "$#" -eq 2
umask 077
mkdir "$2"
directory=$(cd "$2" && pwd -P)
case "$directory" in
    *[!a-zA-Z0-9_./-]*) echo "Use a directory path without spaces or shell characters" >&2; exit 2 ;;
esac
postgres_password=$(openssl rand -hex 32)
redis_password=$(openssl rand -hex 32)
redis_hash=$(printf '%s' "$redis_password" | openssl dgst -sha256 -r)
redis_hash=${redis_hash%% *}
# Redis 7.4 checks the disabled default identity while replaying AOF transactions.
# No client can authenticate as that identity.
printf 'user default off resetpass -@all +select +multi +exec +set +del +pexpireat ~drom:listing:* ~drom:flight:* ~drom:egress:*\nuser drom on #%s -@all +ping +getrange +pttl +time +set +multi +exec +discard +eval +get ~drom:listing:* ~drom:flight:* ~drom:egress:* (+del ~drom:flight:* ~drom:egress:*:slot)\n' \
    "$redis_hash" > "$directory/redis.acl"
printf 'redis://drom:%s@%s:6379/0\n' "$redis_password" "$redis_host" > "$directory/redis.url"
# Compose mounts local secrets as files. The parent stays private on the host.
chmod 0444 "$directory/redis.acl" "$directory/redis.url"
if [ "$1" = prod ]; then
    printf '%s\n' "$postgres_password" > "$directory/postgres.password"
    chmod 0444 "$directory/postgres.password"
    printf '%s\n' "$directory"
    exit 0
fi
printf 'POSTGRES_PASSWORD=%s\nDROM_COMPOSE_REDIS_ACL_FILE=%s\nDROM_COMPOSE_REDIS_URL_FILE=%s\nDROM_LISTINGS_SOURCE=demo\n' \
    "$postgres_password" "$directory/redis.acl" "$directory/redis.url" > "$directory/compose.env"
printf '%s\n' "$directory/compose.env"
