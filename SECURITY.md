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

On first successful load the widget may:

- compile `coast.so` in the plugin directory
- load it with `hyprctl plugin load`
- write `~/.config/hypr/coast.lua` and `require("hypr.coast")` in `input.lua`
- append a load-on-start line to `~/.config/hypr/autostart.lua`
- install an Omarchy `post-update` hook that rebuilds after Hyprland updates

Installing the plugin is consent for those writes. Removing it with
`omarchy plugin remove io.github.alexinslc.coast` leaves the autostart line
harmless if `coast.so` is gone.

Marketplace listing is not a security audit.
