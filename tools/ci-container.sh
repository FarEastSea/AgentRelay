#!/usr/bin/env bash
# Disposable HTTPS test. No registry login, model, host data or permanent certificate.
set -euo pipefail
image=${1:?image required}
arch=${2:?architecture required}
dir=$(mktemp -d)
project="relaycheck${RANDOM}$$"
export OFFICE_IMAGE="$image" OFFICE_BIND=127.0.0.1 OFFICE_TLS_NAME=localhost OFFICE_PORT=18765
cp deploy/nas/compose.yaml "$dir/compose.yaml"
compose() { docker compose --project-name "$project" --file "$dir/compose.yaml" "$@"; }
cleanup() {
  compose down --volumes --remove-orphans
  rm -rf -- "$dir"
}
trap cleanup EXIT
mkdir -m 755 "$dir/tls"
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost \
  -addext subjectAltName=DNS:localhost -out "$dir/tls/cert.pem" -keyout "$dir/tls/key.pem"
# Ephemeral key only. Keep it inside the private job directory.
chmod 644 "$dir/tls/cert.pem"
sudo chown 10001 "$dir/tls/key.pem"
test "$(docker image inspect "$image" --format '{{.Architecture}}')" = "$arch"
export DOCKER_DEFAULT_PLATFORM="linux/$arch"
compose config -q
start() {
  compose up --pull never --no-build -d --wait --wait-timeout 240
  curl -fsS --cacert "$dir/tls/cert.pem" https://localhost:18765/api/health | python -c 'import json,sys; assert json.load(sys.stdin)=={"ok":True}'
  curl -fsS --cacert "$dir/tls/cert.pem" https://localhost:18765/ | grep -q AgentRelay
  compose exec -T office python -B -c 'import os; assert os.getuid()==10001'
}
start
compose exec -T office python -B -c 'from pathlib import Path; import shutil; shutil.copyfile("/data/owner.json","/data/previous.json")'
compose down
start
compose exec -T office python -B -c 'from pathlib import Path; assert Path("/data/owner.json").read_bytes()==Path("/data/previous.json").read_bytes()'
