#!/bin/sh
# Usage: patch.sh PATCHES SOURCES. Every hunk has to apply exactly.
set -eu
for file in "$1"/*.patch; do
  name=$(basename "$file" .patch)
  echo "$name"
  patch -d "$2/$name" -p1 --fuzz=0 --no-backup-if-mismatch < "$file"
done
if find "$2" -name '*.rej' | grep .; then exit 1; fi
