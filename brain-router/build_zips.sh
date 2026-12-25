#!/bin/bash
# Build one zip per skill from the main branch of the private skills repo.
#   build_zips.sh <skills repo> <output folder>
set -euo pipefail
repo=$1 out=$2
mkdir -p "$out"
version=$(git -C "$repo" rev-parse --short origin/main)
git -C "$repo" ls-tree -d --name-only origin/main:skills | while read -r skill; do
  git -C "$repo" archive --format=zip --prefix="$skill/" \
    -o "$(realpath "$out")/$skill-$version.zip" "origin/main:skills/$skill"
  echo "$out/$skill-$version.zip"
done
