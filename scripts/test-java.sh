#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
mkdir -p "$root/.agent-local"
build_dir=$(mktemp -d "$root/.agent-local/f03-t02-build.XXXXXX")
cleanup() { find "$build_dir" -type f -delete; find "$build_dir" -depth -type d -empty -delete; }
trap cleanup EXIT HUP INT TERM
cd "$root"
BUILD_DIR="$build_dir" "$root/scripts/java-smoke.sh"
