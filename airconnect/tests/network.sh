#!/usr/bin/env bash
# Usage: network.sh IMAGE MODE. Tests a bridge against mock devices on a network without a way out.
set -euo pipefail
cd "$(dirname "$0")/.."
export BRIDGE_IMAGE=$1 BRIDGE_MODE=$2
PYTHON_IMAGE=$(sed -n 's/^ARG PYTHON_IMAGE=//p' ../Dockerfile)
CERTIFICATE=$(mktemp -d)
export PYTHON_IMAGE CERTIFICATE
openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=mock -keyout "$CERTIFICATE/key.pem" -out "$CERTIFICATE/cert.pem" 2>/dev/null
chmod -R a+rX "$CERTIFICATE"

compose() { docker compose --profile airplay -f compose.yml -f tests/compose.test.yml "$@"; }
finish() {
  status=$?
  if [ "$status" != 0 ]; then compose logs --no-color --tail 200 || true; fi
  compose down --timeout 2 >/dev/null 2>&1 || true
  exit "$status"
}
trap finish EXIT

send() { # service, action, own address
  compose exec -T "$1" python sender.py "$2" "$3" 172.30.77.2 172.30.77.3 172.30.77.77
}

compose up --detach --pull missing
started=$(docker inspect airconnect-test --format '{{.State.StartedAt}}')
send sender play 172.30.77.4
send rogue refused 172.30.77.77
send sender hostile 172.30.77.4
send sender play 172.30.77.4

echo "Still the same process, with nothing written and nothing reported"
test "$(docker inspect airconnect-test --format '{{.State.Running}} {{.State.StartedAt}}')" = "true $started"
test "$(docker inspect airconnect-test --format '{{.HostConfig.ReadonlyRootfs}} {{.Config.User}} {{len .Mounts}}')" = "true 10001:10001 0"
test -z "$(docker diff airconnect-test)"

echo "Stops cleanly on request, during playback as well"
send sender play 172.30.77.4 >/dev/null 2>&1 &
sleep 6
compose stop airconnect
wait $! || true  # it loses its connection
test "$(docker inspect airconnect-test --format '{{.State.ExitCode}} {{.State.OOMKilled}}')" = "0 false"
if docker logs airconnect-test 2>&1 | grep -E 'Sanitizer|runtime error'; then exit 1; fi
echo "ok: $BRIDGE_IMAGE $BRIDGE_MODE"
