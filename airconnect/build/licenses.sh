#!/bin/sh
set -eu
for component in "$1"/*; do
  for file in "$component"/LICENSE* "$component"/COPYING*; do
    [ -f "$file" ] || continue
    dest="$2/${component##*/}"
    mkdir -p "$dest"
    cp "$file" "$dest/"
  done
done
