# Security Policy

## Scope

Coast is an unsandboxed Omarchy bar widget plus a Hyprland compositor plugin
(`coast.so`) that runs inside the compositor process. It inspects pointer axis
events and posts synthetic high-resolution axis events. It does not use the
network, accounts, or extra daemons.

## Reporting

Do not open a public issue for a suspected security vulnerability. Use GitHub's
private vulnerability reporting for this repository. Include the affected
commit, reproduction steps, impact, and logs with nothing private attached.

## What it touches

The bar widget never invokes a compiler. `coast.so` is built only from a
terminal (`install.sh` or `make`) or from the optional Omarchy post-update
hook you install by running `install.sh`. Loading a `.so` into Hyprland still
runs unsandboxed compositor code. Review the Makefile and `src/` before you
build.

`install.sh` / `coast-settings load` may:

- load an existing `coast.so` with `hyprctl plugin load`
- write `~/.config/hypr/coast.lua` and `require("hypr.coast")` in `input.lua`
- append a load-on-start line to `~/.config/hypr/autostart.lua`
- install an Omarchy `post-update` hook that rebuilds after Hyprland updates

Running `install.sh` is consent for those writes. Removing the plugin with
`omarchy plugin remove io.github.alexinslc.coast` leaves the autostart line
harmless if `coast.so` is gone.

Marketplace listing is not a security audit.
