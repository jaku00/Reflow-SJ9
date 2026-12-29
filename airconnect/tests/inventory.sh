#!/usr/bin/env bash
# Usage: inventory.sh IMAGE. Checks what is in the final image and how it was compiled.
set -euo pipefail
image=$1
test "$(docker image inspect "$image" --format '{{.Config.User}} {{json .Config.ExposedPorts}} {{json .Config.Volumes}}')" = "10001:10001 null null"
files=$(mktemp -d)
container=$(docker create "$image")
docker export "$container" | tar -x -C "$files" --exclude='dev/*' --no-same-owner --no-same-permissions
docker rm "$container" >/dev/null

test "$(find "$files/usr/local/bin" -mindepth 1 -printf '%f\n' | sort | paste -sd' ')" = "aircast airconnect-entrypoint airupnp"
for name in airupnp aircast; do
  binary="$files/usr/local/bin/$name"
  readelf -h "$binary" | grep -q 'DYN (Position-Independent'
  readelf -lW "$binary" | grep -q GNU_RELRO
  readelf -lW "$binary" | grep GNU_STACK | grep -qv E
  readelf -dW "$binary" | grep -q BIND_NOW
  readelf -dW "$binary" | grep NEEDED
  readelf -sW --dyn-syms "$binary" | grep -q __stack_chk_fail
  # No way to start programs, and none of the encoders or helpers that were left out.
  if readelf -sW --dyn-syms "$binary" | grep -E ' (system|popen|execv[pe]*|execl[pe]*|posix_spawnp?|dlopen)(@| |$)'; then exit 1; fi
  if strings "$binary" | grep -iE 'faac|shine_|libmp3|/build/|github.com/.*releases'; then exit 1; fi
done
# Published stock binaries must never end up here (hashes from SECURITY.md).
if find "$files" -type f -size +100k -exec sha256sum {} + | grep -E '^(5a94296938c95bc4|de9ae39eca0d717a|c2564d91fa2f64b2)'; then exit 1; fi
if find "$files" -iname '*updater*' -o -iname '*.zip' -o -name 'gcc' -o -name 'git' -o -name '*.a' | grep .; then exit 1; fi
echo "ok: inventory"
