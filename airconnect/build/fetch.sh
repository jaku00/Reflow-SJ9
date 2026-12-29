#!/bin/sh
# Usage: fetch.sh LOCK DESTINATION. Checks out the exact commits, without build artifacts.
set -eu
lock=$1
dest=$2
grep -v '^#' "$lock" | while read -r name url commit paths; do
  repo="$dest/$name"
  git init -q "$repo"
  git -C "$repo" config core.autocrlf false
  git -C "$repo" remote add origin "$url"
  git -C "$repo" config remote.origin.promisor true
  git -C "$repo" config remote.origin.partialclonefilter blob:none
  # git verifies that the content matches the commit it was asked for.
  git -C "$repo" fetch -q --depth 1 --filter=blob:none origin "$commit"
  set -f
  # shellcheck disable=SC2086
  printf '%s\n' $paths | git -C "$repo" sparse-checkout set --no-cone --stdin
  set +f
  git -C "$repo" -c advice.detachedHead=false checkout -q "$commit"
  test "$(git -C "$repo" rev-parse HEAD)" = "$commit"
  test -z "$(git -C "$repo" status --porcelain)"
  rm -rf "$repo/.git"
  echo "$name $commit"
done
# Nothing that has already been compiled or packed may take part in the build.
found=$(find "$dest" -type f \( -name '*.a' -o -name '*.so*' -o -name '*.o' -o -name '*.lib' \
  -o -name '*.dll' -o -name '*.exe' -o -name '*.dylib' -o -name '*.zip' -o -name '*.gz' \))
if [ -n "$found" ]; then
  echo "prebuilt files found: $found" >&2
  exit 1
fi
