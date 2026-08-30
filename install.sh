#!/usr/bin/env bash
# Build coast.so in this terminal, then load it into Hyprland.
# Run after `omarchy plugin add`. Do not invoke a compiler from the bar.

set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"

make -C "$DIR"
"$DIR/bin/coast-settings" load
echo
echo "Coast is loaded. You can close this window."
