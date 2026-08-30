#!/usr/bin/env bash
# Build coast.so in this terminal, then load it into Hyprland.
# Run after `omarchy plugin add`. Do not invoke a compiler from the bar.

set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"

make -C "$DIR"
exec "$DIR/bin/coast-settings" load
