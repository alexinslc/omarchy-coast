# Coast

Smooth mouse-wheel scrolling for [Omarchy](https://omarchy.org) / Hyprland.
Click the mouse icon to enable it, set distance and smoothness, and restore
defaults. The panel follows your active Omarchy theme.

<p align="center">
  <img src="preview.png" alt="Coast settings panel" width="320">
</p>

Linux compositor plugin for [Coast on macOS](https://github.com/alexinslc/coast).
Same physics and defaults: no auto-scroll, no button remaps.

[Plugin website](https://omarchy.alexinslc.com/coast/)

## Install

```bash
omarchy plugin add https://github.com/alexinslc/omarchy-coast.git --enable
```

Click the new mouse icon and choose **Install**. That opens a terminal, compiles
`coast.so` for this Hyprland from this checkout, checks the file hash, loads
it, and starts it with your session. No network, no root. Headers come from
the `hyprland` package.

Do not load a prebuilt `.so` from a GitHub release. Hyprland plugin ABI is not
stable.

## Features

- Discrete wheel ticks become inertial glides (velocity plus friction)
- Repeated ticks add speed; reverse ticks apply opposite velocity
- Touchpad stays 1:1 while fingers are down; optional flick-coast after lift
- Pixel-based mice pass through, matching Mac Coast
- Enable/disable, smoothness, distance, speed, easing, restore defaults
- Rebuild after a compositor update from the same Install button

| Setting | Default |
| --- | --- |
| Distance | 22 axis units / tick |
| Speed | 1.0× |
| Smoothness | 0.80 s |
| Easing | inertia |
| Touchpad flick-coast | on |

Click the mouse icon to change these, or edit `~/.config/hypr/coast.lua`.

## Uninstall

```bash
omarchy plugin remove io.github.alexinslc.coast
```

That also unloads `coast.so` and drops Coast's Hyprland config, autostart line,
and helper files.

## Privacy

- Runs inside Hyprland. It only inspects pointer axis events and posts
  synthetic high-resolution axis events.
- No network, accounts, or extra daemons.
- The bar helper talks to `hyprctl` on this machine only.

See [SECURITY.md](SECURITY.md).

## Development

```bash
omarchy plugin validate .
make test
make security
```

`make security` is the same automated baseline the marketplace bot runs on
submissions. `manifest.json` must stay at the repository root.

## License

[MIT](LICENSE). Physics ported from [alexinslc/coast](https://github.com/alexinslc/coast).
