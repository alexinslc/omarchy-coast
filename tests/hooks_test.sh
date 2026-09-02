#!/usr/bin/env bash
# Isolated tests for leftover cleanup. Does not touch the live Hyprland plugin.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORKDIR="$(mktemp -d "${TMPDIR:-/tmp}/coast-hooks-test.XXXXXX")"
cleanup_workdir() { rm -rf "$WORKDIR"; }
trap cleanup_workdir EXIT

export HOME="${WORKDIR}/home"
export XDG_RUNTIME_DIR="${WORKDIR}/runtime"
export PYTHONDONTWRITEBYTECODE=1
unset XDG_CONFIG_HOME XDG_STATE_HOME XDG_DATA_HOME
mkdir -p "$HOME" "$XDG_RUNTIME_DIR"

PLUGIN_ID="io.github.alexinslc.coast"
PLUGIN_DIR="${HOME}/.config/omarchy/plugins/${PLUGIN_ID}"
HYPR="${HOME}/.config/hypr"
SHARE="${HOME}/.local/share/omarchy-coast"
HOOK="${HOME}/.config/omarchy/hooks/post-update.d/rebuild-coast"

mkdir -p "$PLUGIN_DIR" "$HYPR" "$(dirname "$HOOK")" "$SHARE"
cp -f "$ROOT/hooks/cleanup" "$ROOT/hooks/watch" "$ROOT/hooks/load-plugin" "$ROOT/bin/coast_lib.py" "$SHARE/"
chmod 755 "$SHARE/cleanup" "$SHARE/watch" "$SHARE/load-plugin"
chmod 644 "$SHARE/coast_lib.py"

cat >"${HYPR}/input.lua" <<'EOF'
hl.input({})
require("hypr.coast")
-- keep me
EOF

cat >"${HYPR}/autostart.lua" <<EOF
-- Extra autostart processes.
o.exec_on_start("test -f ${PLUGIN_DIR}/coast.so && hyprctl plugin load ${PLUGIN_DIR}/coast.so")
o.exec_on_start("unrelated")
EOF

echo "-- coast settings" >"${HYPR}/coast.lua"
echo "#!/bin/bash" >"$HOOK"
chmod 755 "$HOOK"
echo "fake so" >"${PLUGIN_DIR}/coast.so"

fail() { echo "FAIL: $*" >&2; exit 1; }

echo "== cleanup removes only Coast leftovers =="
"$SHARE/cleanup"
[[ ! -e ${HYPR}/coast.lua ]] || fail "coast.lua still present"
[[ ! -e $HOOK ]] || fail "post-update hook still present"
[[ ! -d $SHARE ]] || fail "share dir still present"
grep -q 'require("hypr.coast")' "${HYPR}/input.lua" && fail "require line remains"
grep -q 'hl.input' "${HYPR}/input.lua" || fail "input.lua lost unrelated lines"
grep -q 'unrelated' "${HYPR}/autostart.lua" || fail "autostart lost unrelated lines"
grep -q "$PLUGIN_ID" "${HYPR}/autostart.lua" && fail "coast autostart line remains"
[[ -d $PLUGIN_DIR ]] || fail "cleanup should not delete the plugin checkout"

echo "== cleanup is idempotent =="
mkdir -p "$SHARE"
cp -f "$ROOT/hooks/cleanup" "$ROOT/bin/coast_lib.py" "$SHARE/"
chmod 755 "$SHARE/cleanup"
chmod 644 "$SHARE/coast_lib.py"
"$SHARE/cleanup"
grep -q 'hl.input' "${HYPR}/input.lua" || fail "second cleanup damaged input.lua"

echo "== watch fires cleanup when the plugin directory disappears =="
mkdir -p "$PLUGIN_DIR" "$SHARE" "$(dirname "$HOOK")"
cp -f "$ROOT/hooks/cleanup" "$ROOT/hooks/watch" "$ROOT/bin/coast_lib.py" "$SHARE/"
chmod 755 "$SHARE/cleanup" "$SHARE/watch"
chmod 644 "$SHARE/coast_lib.py"
echo "-- coast settings" >"${HYPR}/coast.lua"
echo "require(\"hypr.coast\")" >>"${HYPR}/input.lua"
echo "o.exec_on_start(\"hyprctl plugin load ${PLUGIN_DIR}/coast.so\")" >>"${HYPR}/autostart.lua"
echo "hook" >"$HOOK"

"$SHARE/watch"
sleep 0.2
[[ -f ${HYPR}/coast.lua ]] || fail "watch cleaned up before the directory was removed"

rm -rf "$PLUGIN_DIR"
for _ in $(seq 1 80); do
  [[ -e ${HYPR}/coast.lua || -d $SHARE ]] || break
  sleep 0.1
done
[[ ! -e ${HYPR}/coast.lua ]] || fail "watch did not remove coast.lua after plugin dir delete"
[[ ! -d $SHARE ]] || fail "watch did not remove share dir"
grep -q 'require("hypr.coast")' "${HYPR}/input.lua" && fail "watch left require line"
[[ ! -e $HOOK ]] || fail "watch left post-update hook"

echo "OK"
