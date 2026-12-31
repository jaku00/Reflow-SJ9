#!/usr/bin/env bash
# Usage: settings.sh IMAGE. Wrong or missing settings must keep the bridge from starting.
set -euo pipefail
cd "$(dirname "$0")/.."
image=$1

refused() { # expected message, then NAME=value overrides
  message=$1
  shift
  args=()
  for setting in AIRCONNECT_MODE=dlna AIRCONNECT_BIND=192.168.7.10 AIRCONNECT_SPEAKER=192.168.7.29 \
    AIRCONNECT_SENDERS=192.168.7.0/24 "$@"; do args+=(--env "$setting"); done
  if output=$(timeout 20 docker run --rm --network none --read-only --cap-drop ALL \
    --security-opt no-new-privileges:true "${args[@]}" "$image" 2>&1); then
    echo "started with: $*"; exit 1
  fi
  grep -q "$message" <<<"$output" || { echo "unexpected answer to $*: $output"; exit 1; }
}

refused AIRCONNECT_MODE AIRCONNECT_MODE=
refused AIRCONNECT_MODE AIRCONNECT_MODE=/bin/sh
for value in "" 192.0.2.10 8.8.8.8 "192.168.7.10 -z" $'192.168.7.10\n-z' 0.0.0.0; do refused AIRCONNECT_BIND "AIRCONNECT_BIND=$value"; done
for value in "" 192.0.2.29 8.8.8.8 speaker.local "192.168.7.29/24"; do refused AIRCONNECT_SPEAKER "AIRCONNECT_SPEAKER=$value"; done
refused "must differ" AIRCONNECT_SPEAKER=192.168.7.10
for value in "" 192.0.2.0/24 0.0.0.0/0 10.0.0.0/8 192.168.7.1/24 192.168.7.0 192.168.7.0/33 "192.168.7.0/24 "; do
  refused AIRCONNECT_SENDERS "AIRCONNECT_SENDERS=$value"; done
for value in mp3 aac "flac -k" "flac:9"; do refused AIRCONNECT_CODEC "AIRCONNECT_CODEC=$value"; done
refused pcm AIRCONNECT_MODE=cast AIRCONNECT_CODEC=pcm
for value in 80 65521 100000 1e4 abc; do refused AIRCONNECT_PORT "AIRCONNECT_PORT=$value"; done
for value in x "1000 -k" 100000 1000: :f 1000:x 1:2:3 "$(printf '1000\n-k')"; do refused AIRCONNECT_LATENCY "AIRCONNECT_LATENCY=$value"; done
# Valid settings, but no such interface.
for value in 1000 1000:2000 1000:2000:f 0:500; do refused "Cannot start" "AIRCONNECT_LATENCY=$value"; done
refused "Cannot start" AIRCONNECT_MODE=dlna
refused "Cannot start" AIRCONNECT_MODE=cast

echo "Nothing starts by default and the service has no access to the NAS or Docker"
test -z "$(docker compose -f compose.yml config --services)"
docker compose --profile airplay -f compose.yml config --format json | jq -e '
  (.services | keys) == ["airconnect"] and (.volumes // {}) == {} and .name == "reflow-airplay"
  and (.services.airconnect | .read_only and .restart == "no" and .user == "10001:10001"
    and .cap_drop == ["ALL"] and .security_opt == ["no-new-privileges:true"]
    and ((.volumes // []) + (.devices // []) + (.cap_add // []) + (.tmpfs // [])) == []
    and (.privileged // false | not) and (.pid // "") == "")' >/dev/null
echo "ok: settings"
