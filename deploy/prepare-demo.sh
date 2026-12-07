#!/bin/sh
# Prepare an isolated loopback demonstration with its own synthetic certificate.
set -eu
umask 077

case "${1:-}" in
    showcase) mode=showcase; http=18448; https=18449; ip=10.232.60.2; subnet=10.232.60.0/27; range=10.232.60.16/28 ;;
    demo) mode=demo; http=19448; https=19449; ip=10.232.60.34; subnet=10.232.60.32/27; range=10.232.60.48/28 ;;
    *) printf '%s\n' 'Usage: sh deploy/prepare-demo.sh {showcase|demo} PRIVATE_DIRECTORY' >&2; exit 2 ;;
esac
test "$#" -eq 2
repo=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
mkdir -p -- "$2"
home=$(CDPATH='' cd -- "$2" && pwd)
if [ -e "$home/compose.env" ] || [ -e "$home/secrets" ] || [ -e "$home/tls" ]; then
    printf '%s\n' 'The demo already has files. Reuse its original private directory.' >&2
    exit 2
fi
sh "$repo/backend/prepare-compose.sh" prod "$home/secrets" >/dev/null
mkdir -m 700 -- "$home/tls"
docker_home=$home
case "$(uname -s)" in
    MINGW*|MSYS*|CYGWIN*) docker_home=$(cd "$home" && pwd -W) ;;
esac
openssl req -x509 -newkey rsa:2048 -nodes -days 14 -subj '/CN=Drom Profit local demo CA' \
    -addext 'basicConstraints=critical,CA:TRUE' -addext 'keyUsage=critical,keyCertSign,cRLSign' \
    -keyout "$docker_home/ca.key" -out "$docker_home/ca.pem"
openssl req -new -newkey rsa:2048 -nodes -subj '/CN=drom-profit.ru' \
    -keyout "$docker_home/tls/privkey.pem" -out "$docker_home/server.csr"
printf '%s\n' 'subjectAltName=DNS:drom-profit.ru' 'extendedKeyUsage=serverAuth' > "$docker_home/server.ext"
openssl x509 -req -in "$docker_home/server.csr" -CA "$docker_home/ca.pem" -CAkey "$docker_home/ca.key" -CAcreateserial \
    -days 14 -extfile "$docker_home/server.ext" -out "$docker_home/tls/fullchain.pem"
openssl verify -x509_strict -CAfile "$docker_home/ca.pem" "$docker_home/tls/fullchain.pem"
cat > "$home/compose.env" <<EOF
DROM_PROD_BACKEND_IMAGE=drom-profit-r1-backend:local
DROM_PROD_WEB_IMAGE=drom-profit-r1-web:local
DROM_PROD_SECRETS_DIR='$docker_home/secrets'
DROM_PROD_TLS_DIR='$docker_home/tls'
DROM_PROD_HTTP_PORT=$http
DROM_PROD_HTTPS_PORT=$https
DROM_PROD_APP_SUBNET=$subnet
DROM_PROD_APP_IP_RANGE=$range
DROM_PROD_NGINX_APP_IP=$ip
DROM_PROD_IMPORT_MODE=$mode
DROM_LISTINGS_ACCESS_APPROVED=no
EOF
