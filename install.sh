#!/usr/bin/env bash
# Build coast.so in this terminal, then load it into Hyprland.
# Run after `omarchy plugin add` from the plugin directory.
# The bar never invokes a compiler; this script is the consent surface.

set -euo pipefail
umask 077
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

cat <<EOF
Coast install (no network, no root)

  Verify this checkout is an exact source tree (clean git HEAD, or the
    named src/ files only)
  Compile coast.so with /usr/bin/g++ in a private staging directory
  Bind the artifact SHA-256 before loading it into Hyprland
  Unload any already-mapped coast.so, then load the bound file
  Write ~/.config/hypr/coast.lua (settings only)
  Add require("hypr.coast") to ~/.config/hypr/input.lua
  Add a load-on-start line to ~/.config/hypr/autostart.lua
  Install ~/.local/share/omarchy-coast helpers and a user systemd unit
    so omarchy plugin remove also unloads the compositor plugin
  Install a post-update hook that does not compile; it only
    cleans up if the plugin folder is already gone

EOF

# Unload a live mapping before replacing coast.so. Overwriting a mapped
# plugin binary crashes Hyprland.
if ! "${DIR}/bin/coast-settings" install; then
  echo "Install failed." >&2
  exit 1
fi

echo
echo "Coast is loaded. You can close this window."
echo "Remove later with: omarchy plugin remove ${PLUGIN_ID}"
