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

`install.sh` refuses to run as root, refuses to run from anywhere except
`~/.config/omarchy/plugins/io.github.alexinslc.coast/`, unloads any already
mapped `coast.so` before compiling (overwriting a live plugin binary has
crashed Hyprland), then `make`s local sources and loads the result with
`hyprctl`. There is no network fetch and no privilege escalation.

Review the Makefile and `src/` before you build. Loading a `.so` into Hyprland
is unsandboxed compositor code; that is inherent to Hyprland plugins, not
hidden by this installer.

## What Install writes

`install.sh` / `coast-settings load` may:

- write `coast.so` in the plugin directory
- load it with `hyprctl plugin load`
- write `~/.config/hypr/coast.lua` (settings only; it does not load the plugin)
- add `require("hypr.coast")` to `~/.config/hypr/input.lua`
- add a load-on-start line to `~/.config/hypr/autostart.lua`
- copy `watch` and `cleanup` into `~/.local/share/omarchy-coast/`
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
is a no-op if `coast.so` is missing, then the watcher cleans leftovers if any
remain.

The post-update hook never compiles C++ in the background.

## Marketplace listing is not a security audit
