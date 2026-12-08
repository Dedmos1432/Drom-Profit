#!/bin/sh
# Generate independent credentials for one Compose project.
set -eu

case "${1:-}" in
    dev|prod|prod-roles|prod-monitor) redis_host=redis ;;
    test) redis_host=redis-test ;;
    *) echo "Usage: sh prepare-compose.sh {dev|test|prod|prod-roles|prod-monitor} DIRECTORY" >&2; exit 2 ;;
esac
test "$#" -eq 2
umask 077
case "$1" in
    prod-roles|prod-monitor) ;;
    *) mkdir "$2" ;;
esac
directory=$(cd "$2" && pwd -P)
case "$directory" in
    *[!a-zA-Z0-9_./-]*) echo "Use a directory path without spaces or shell characters" >&2; exit 2 ;;
esac
create_role_passwords() {
    for role in migration runtime backup; do
        file="$directory/postgres.$role.password"
        if [ -e "$file" ] || [ -L "$file" ]; then
            echo "PostgreSQL role password file already exists" >&2
            exit 2
        fi
    done
    for role in migration runtime backup; do
        file="$directory/postgres.$role.password"
        password=$(openssl rand -hex 32)
        (set -C; printf '%s\n' "$password" > "$file")
        chmod 0444 "$file"
    done
}

create_observer_passwords() {
    postgres_file="$directory/postgres.observer.password"
    redis_file="$directory/redis.observer.password"
    for file in "$postgres_file" "$redis_file"; do
        if [ -e "$file" ] || [ -L "$file" ]; then
            echo "Observer password file already exists" >&2
            exit 2
        fi
    done
    if grep -q '^user drom_observer ' "$directory/redis.acl"; then
        echo "Redis observer already provisioned" >&2
        exit 2
    fi
    observer_password=$(openssl rand -hex 32)
    observer_hash=$(printf '%s' "$observer_password" | openssl dgst -sha256 -r)
    observer_hash=${observer_hash%% *}
    observer_postgres_password=$(openssl rand -hex 32)
    acl_tmp=$(mktemp "$directory/redis.acl.XXXXXX")
    trap 'rm -f "$acl_tmp"' EXIT
    cat "$directory/redis.acl" > "$acl_tmp"
    printf 'user drom_observer on #%s -@all +ping +info +get +pttl +time ~drom:egress:*:state ~drom:egress:*:slot\n' \
        "$observer_hash" >> "$acl_tmp"
    (set -C; printf '%s\n' "$observer_postgres_password" > "$postgres_file")
    (set -C; printf '%s\n' "$observer_password" > "$redis_file")
    chmod 0444 "$acl_tmp" "$postgres_file" "$redis_file"
    mv -f "$acl_tmp" "$directory/redis.acl"
    trap - EXIT
}

case "$1" in
    prod-roles|prod-monitor)
        test -s "$directory/postgres.password"
        test -s "$directory/redis.acl"
        test -s "$directory/redis.url"
        if [ "$1" = prod-roles ]; then
            create_role_passwords
        fi
        create_observer_passwords
        printf '%s\n' "$directory"
        exit 0
        ;;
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
    create_role_passwords
    create_observer_passwords
    printf '%s\n' "$directory"
    exit 0
fi
printf 'POSTGRES_PASSWORD=%s\nDROM_COMPOSE_REDIS_ACL_FILE=%s\nDROM_COMPOSE_REDIS_URL_FILE=%s\nDROM_LISTINGS_SOURCE=demo\n' \
    "$postgres_password" "$directory/redis.acl" "$directory/redis.url" > "$directory/compose.env"
printf '%s\n' "$directory/compose.env"
