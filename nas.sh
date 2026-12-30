#!/bin/sh
# Use a private Compose project and a release-specific image tag.
set -eu
umask 077
cd "$(dirname "$0")"
case "$(uname -m)" in
  x86_64|amd64) arch=amd64 ;;
  arm64|aarch64) arch=arm64 ;;
  *) echo "Unsupported CPU" >&2; exit 2 ;;
esac
compose() { docker compose -f compose.offline.yaml "$@"; }
case "${1:-status}" in
  verify|start)
    test -s tls/cert.pem && test -s tls/key.pem || { echo "Missing TLS files" >&2; exit 1; }
    image="AgentRelayDocker-$arch.tar.gz"
    test -f "$image" || { echo "Missing $image" >&2; exit 1; }
    test -f SHA256SUMS.txt || { echo "Missing SHA256SUMS.txt" >&2; exit 1; }
    digest=$(awk -v n="$image" '$2 == n {print $1}' SHA256SUMS.txt)
    test "${#digest}" = 64 || { echo "Missing or duplicate checksum" >&2; exit 1; }
    printf '%s  %s\n' "$digest" "$image" | sha256sum -c -
    compose config -q
    test "$1" = start || exit 0
    docker load -i "$image"
    compose run --rm --no-deps --entrypoint python office -B -c 'import ssl,os; ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain("/tls/cert.pem","/tls/key.pem"); assert os.access("/data",os.W_OK|os.X_OK), "Volume permissions"'
    compose up --no-build --pull never -d --wait --wait-timeout 180
    ;;
  status) compose ps ;;
  stop) compose down ;;
  *) echo "Usage: sh nas.sh verify|start|status|stop" >&2; exit 2 ;;
esac
