#!/usr/bin/env bash
# Build the website (L7) in a copy of web/ on a local disk.
#
# For a project folder on a disk without symbolic links (exFAT), which npm needs in
# node_modules/.bin. This script mirrors web/ to a local folder, installs the locked
# dependencies, builds the static site and copies it back to web/out/. On an ordinary
# disk, `cd web && npm ci && npm run build` does the same.
#
# Usage: tools/web_build.sh            (build folder: $HDVC_WEB_BUILD_DIR or $TMPDIR/hdvc-web)
set -euo pipefail
export NEXT_TELEMETRY_DISABLED=1   # no usage data sent to the Next.js team
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BUILD="${HDVC_WEB_BUILD_DIR:-${TMPDIR:-/tmp}/hdvc-web}"
mkdir -p "$BUILD"
rsync -a --delete --exclude node_modules --exclude .next --exclude out --exclude '._*' --exclude .DS_Store \
  "$ROOT/web/" "$BUILD/"
cd "$BUILD"
if [ -f package-lock.json ]; then
  npm ci --no-audit --no-fund
else
  npm install --no-audit --no-fund
  cp package-lock.json "$ROOT/web/package-lock.json"
fi
npm run build
mkdir -p "$ROOT/web/out"
rsync -a --delete --exclude '._*' "$BUILD/out/" "$ROOT/web/out/"
echo "Site built: $ROOT/web/out (build folder $BUILD)"
