# Security Policy

## Scope

Coast is an unsandboxed Omarchy bar widget plus a Hyprland compositor plugin
(`coast.so`) that runs inside the compositor process. It inspects pointer axis
events and posts synthetic high-resolution axis events. It does not use the
network, accounts, extra daemons, or sudo.

## Reporting

Do not open a public issue for a suspected security vulnerability. Use GitHub's
private vulnerability reporting for this repository. Include the affected
commit, reproduction steps, impact, and logs with nothing private attached.

## Install is explicit and visible

The bar widget never invokes a compiler. The first-launch Install button opens
a visible terminal that runs `install.sh` from the Omarchy plugin directory.

`install.sh` refuses to run as root and refuses to run from anywhere except
`~/.config/omarchy/plugins/io.github.alexinslc.coast/`. It unloads any already
mapped `coast.so` before replacing the file (overwriting a live plugin binary
has crashed Hyprland). There is no network fetch and no privilege escalation.

The build does not run `make -C` on the live checkout. It takes a clean exact
tree (git HEAD of the named `src/` files, or those files only), compiles with
`/usr/bin/g++` in a private staging directory, records the SHA-256 of the
resulting ELF shared object, and loads that bound artifact. Hyprland plugin
ABI is not stable; do not load a prebuilt `.so`.

Loading a `.so` into Hyprland is unsandboxed compositor code. That is inherent
to Hyprland plugins, not hidden by this installer. Review `src/` before you
build.

## Config writes

Hyprland Lua files, the user systemd unit, and helper copies are written
through a root-to-leaf no-follow directory walk. Reads refuse symlinks, FIFOs,
and non-regular files, and they are size-capped. Writes lock, snapshot a
backup, then replace via an exclusive same-directory temp, fsync, and rename.
A symlink at the destination is replaced, not followed.

Helper processes run in their own group with a deadline and a live output cap.
Panel errors are shown as plain text.

## What Install writes

`install.sh` / `coast-settings install` may:

- write `coast.so` in the plugin directory
- load it with `hyprctl plugin load` after the hash check
- write `~/.config/hypr/coast.lua` (Coast settings plus optional tap-to-click)
- add `require("hypr.coast")` to `~/.config/hypr/input.lua`
- add a load-on-start line to `~/.config/hypr/autostart.lua`
- copy helpers into `~/.local/share/omarchy-coast/`
- enable a user systemd unit (`omarchy-coast-watch`) that restarts the
  watcher if it crashes, so `omarchy plugin remove` still unloads `coast.so`
- install an Omarchy `post-update` hook that does **not** compile; it only
  removes leftovers if the plugin folder is already gone

Running `install.sh` is consent for those writes.

## Removal

`omarchy plugin remove io.github.alexinslc.coast` deletes the plugin checkout.
Omarchy does not run plugin uninstall hooks, so Coast installs a small watcher
outside that checkout. When the plugin directory disappears, the watcher
unloads `coast.so` and drops the files listed above. After a reboot, autostart
is a no-op if the bound artifact is missing, then the watcher cleans leftovers
if any remain.

The post-update hook never compiles C++ in the background.

## Marketplace listing is not a security audit
