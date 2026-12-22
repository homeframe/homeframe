#!/usr/bin/env bash
# The demo house the iPhone and iPad app bundles for "Try a demo house" (docs/DEMO.md,
# "In the apps"): the Android tablet's board page, made by tv-app/scripts/demo-assets.sh
# from the in-browser demo's source and fixtures, copied into ios-app/demo-assets/demo
# (never committed). The app's "Bundle the demo house" build phase copies it into the
# app; a release build refuses to go without it. Run it before scripts/test.sh copies
# ios-app/ to a Mac: the Mac needs no node.
#
#   ios-app/scripts/demo-assets.sh        (DEMO_NODE=local: node on PATH, not docker)
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
"$here/../tv-app/scripts/demo-assets.sh" tablet
src="$here/../tv-app/demo-assets/tablet/demo"
[ -f "$src/app/index.html" ] || { echo "demo-assets: the board page was not built" >&2; exit 1; }
rm -rf "$here/demo-assets"
mkdir -p "$here/demo-assets"
cp -R "$src" "$here/demo-assets/demo"
echo "demo-assets: ios $(du -sh "$here/demo-assets" | cut -f1)"
