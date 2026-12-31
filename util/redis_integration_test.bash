#!/usr/bin/env bash
#####################################################################
# Project:       Juniper
# Application:   juniper_canopy
# File Name:     util/redis_integration_test.bash
# Author:        Paul Calnon
# License:       MIT License
#
# Description:
#    Runs src/tests/integration/test_redis_real_instance.py against two
#    throwaway Redis servers in Docker: a plain one, and one that serves
#    TLS only and wants a password. Needs docker, openssl and an
#    environment with canopy's test dependencies.
#
# Usage:
#    bash util/redis_integration_test.bash     # PYTHON=... picks the interpreter
#####################################################################
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
IMAGE="redis:7.4-alpine" # what juniper-deploy's docker-compose.yml runs
PYTHON="${PYTHON:-python}"
mkdir -p tmp
WORK="$(mktemp -d "$PWD/tmp/redis-test.XXXXXX")"
PLAIN="" TLS=""
cleanup() {
    [[ -z "$PLAIN$TLS" ]] || docker rm -f $PLAIN $TLS >/dev/null
    rm -rf "$WORK"
}
trap cleanup EXIT

# Python 3.13+ refuses a CA certificate without a key usage extension.
EC=(-newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes)
openssl req -x509 "${EC[@]}" -keyout "$WORK/ca.key" -out "$WORK/ca.crt" -days 2 -subj /CN=redis-test-ca \
    -addext keyUsage=critical,keyCertSign,cRLSign 2>/dev/null
openssl req "${EC[@]}" -keyout "$WORK/tls.key" -out "$WORK/tls.csr" -subj /CN=redis 2>/dev/null
printf 'subjectAltName=DNS:localhost\nauthorityKeyIdentifier=keyid\nsubjectKeyIdentifier=hash\n' >"$WORK/ext"
openssl x509 -req -in "$WORK/tls.csr" -CA "$WORK/ca.crt" -CAkey "$WORK/ca.key" -CAcreateserial -days 2 \
    -out "$WORK/tls.crt" -extfile "$WORK/ext" 2>/dev/null
echo "test-password" >"$WORK/password"
# The server runs as another user, and these files live for one run.
chmod 755 "$WORK"
chmod 644 "$WORK"/*

PLAIN="$(docker run -d -p 127.0.0.1::6379 "$IMAGE")"
TLS="$(docker run -d -p 127.0.0.1::6379 -v "$WORK:/tls:ro" "$IMAGE" redis-server --port 0 --tls-port 6379 \
    --tls-cert-file /tls/tls.crt --tls-key-file /tls/tls.key --tls-ca-cert-file /tls/ca.crt \
    --tls-auth-clients no --requirepass test-password)"
port() { docker port "$1" 6379/tcp | head -n 1 | sed 's/.*://'; }
for server in "$PLAIN" "$TLS"; do
    for _ in {1..30}; do
        docker logs "$server" 2>&1 | grep -q "Ready to accept connections" && continue 2
        sleep 0.5
    done
    echo "Redis did not start:" >&2
    docker logs "$server" >&2
    exit 1
done

run() { env REDIS_INTEGRATION_TEST=1 "$@" "$PYTHON" -m pytest src/tests/integration/test_redis_real_instance.py -q --timeout=60; }
echo "── plain Redis ──"
run REDIS_URL="redis://localhost:$(port "$PLAIN")/0"
echo "── TLS-only Redis with a password ──"
run REDIS_URL="rediss://localhost:$(port "$TLS")/0" REDIS_CA_FILE="$WORK/ca.crt" REDIS_PASSWORD_FILE="$WORK/password"
