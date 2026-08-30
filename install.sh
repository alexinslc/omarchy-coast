#!/usr/bin/env bash
# Build coast.so in this terminal, then load it into Hyprland.
# Run after `omarchy plugin add` from the plugin directory.
# The bar never invokes a compiler; this script is the consent surface.

set -euo pipefail
umask 022
PATH="/usr/bin:/bin"
export PATH

if [[ ${EUID:-$(id -u)} -eq 0 ]]; then
  echo "Refusing to run as root." >&2
  exit 1
fi

DIR="$(cd "$(dirname "$0")" && pwd)"
PLUGIN_ID="io.github.alexinslc.coast"
EXPECTED="${HOME}/.config/omarchy/plugins/${PLUGIN_ID}"

if [[ $DIR != "$EXPECTED" ]]; then
  echo "Run this from ${EXPECTED} after:" >&2
  echo "  omarchy plugin add https://github.com/alexinslc/omarchy-coast.git --enable" >&2
  echo "Developer copy from a checkout: make install" >&2
  exit 1
fi

SO="${DIR}/coast.so"

cat <<EOF
Coast install (no network, no sudo)

  Compile ${SO} for this Hyprland (writes a temp file, then mv)
  Unload any already-mapped coast.so, then load the new file
  Overwriting a live plugin binary crashes Hyprland; this path does not
  Write ~/.config/hypr/coast.lua (settings only)
  Add require("hypr.coast") to ~/.config/hypr/input.lua
  Add a load-on-start line to ~/.config/hypr/autostart.lua
  Install ~/.local/share/omarchy-coast/{watch,cleanup} and a user
    systemd unit so omarchy plugin remove also unloads the compositor plugin
  Install a post-update hook that does not compile; it only
    cleans up if the plugin folder is already gone

EOF

# Compile to a temp file then mv (see Makefile) so a mapped coast.so is
# never truncated. Unload the old mapping before loading the new file.
make -C "$DIR"
if command -v hyprctl >/dev/null 2>&1; then
  hyprctl plugin unload "$SO" || true
  if hyprctl plugin list 2>/dev/null | grep -q 'Plugin coast '; then
    echo "Hyprland still has Coast mapped. The new coast.so is on disk." >&2
    echo "Restart the compositor, then run this script again to load it." >&2
    exit 1
  fi
fi
"${DIR}/bin/coast-settings" load

echo
echo "Coast is loaded. You can close this window."
echo "Remove later with: omarchy plugin remove ${PLUGIN_ID}"
