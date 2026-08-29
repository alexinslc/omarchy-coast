# Coast for Omarchy

**Smooth mouse-wheel scrolling for Hyprland.**
Turn every wheel tick into a fluid, adjustable glide—without changing the feel of your touchpad.

This is the Linux compositor plugin for [Coast](https://github.com/alexinslc/coast), the macOS menu-bar app. Same physics, same defaults, same exclusions: no auto-scroll, no button remaps, no helpers.

## What it does

Discrete mouse-wheel ticks become inertial glides (velocity plus friction). Repeated ticks add speed. Reverse ticks apply opposite velocity. Touchpad and other continuous input passes through unchanged.

Wayland defaults use inertial coasting (velocity + friction). `cubic` is the Mac Coast tween if you want that instead.

| Setting | Default | Range |
|---|---:|---|
| Distance | 22 axis units / tick | 8–80 |
| Speed | 1.0× | 0.25–4.0 |
| Smoothness | 0.80 s | 0.20–4.00 |
| Easing | `inertia` | `inertia`, `cubic`, `quadratic`, `linear` |
| Reverse vertical / horizontal | off | bool |

Rebuild this plugin after every Hyprland update. Hyprland plugins have no stable ABI.

## Build

Requires Hyprland development headers matching the running compositor (Omarchy currently ships Hyprland 0.56.x).

```sh
sudo pacman -S hyprland  # headers are in the package
cd ~/Projects/omarchy-coast
make
make test
```

That produces `coast.so` in this directory.

## Load

Path must be absolute:

```sh
hyprctl plugin load /home/alexinslc/Projects/omarchy-coast/coast.so
```

To load at login, add this to `~/.config/hypr/autostart.lua`:

```lua
hl.permission("/usr/bin/hyprctl", "plugin", "allow")
hl.permission("/ABS/PATH/TO/omarchy-coast/coast.so", "plugin", "allow")
o.exec_on_start("hyprctl plugin load /ABS/PATH/TO/omarchy-coast/coast.so")
```

Plugin permission rules apply on the next Hyprland start, not on `hyprctl reload`.

Unload:

```sh
hyprctl plugin unload /home/alexinslc/Projects/omarchy-coast/coast.so
```

After rebuilding:

```sh
hyprctl plugin unload /home/alexinslc/Projects/omarchy-coast/coast.so
hyprctl plugin load /home/alexinslc/Projects/omarchy-coast/coast.so
```

## Configure

In `~/.config/hypr/hyprland.lua` or `~/.config/hypr/input.lua`:

```lua
hl.config({
  plugin = {
    coast = {
      enabled = true,
      speed = 1.0,
      distance = 22.0,
      smoothness = 0.80,
      easing = "inertia",
      reverse_vertical = false,
      reverse_horizontal = false,
    },
  },
})
```

Hyprland reloads config on save. Changing Coast settings cancels any glide already in flight, same as the Mac app.

## Bar panel

A small Omarchy bar widget lets you toggle Coast and drag smoothness, distance, speed, and easing. Changes apply immediately and are saved to `~/.config/hypr/coast.lua`.

```sh
make install-ui
```

That copies the widget to `~/.config/omarchy/plugins/io.github.alexinslc.coast/` and puts it on the right side of the bar. Click the mouse icon.

## Privacy

The plugin runs inside Hyprland. It only inspects pointer axis events, posts synthetic high-resolution axis events, and stores no input. No network, accounts, or extra processes.

## Known limitations

- Hyprland plugin ABI: rebuild after compositor updates.
- Some mice emit continuous/pixel events; those pass through and are not smoothed, matching Mac Coast.
- Apps that count wheel *events* instead of distance can still jump. Coast emits high-res axis with no discrete line ticks to avoid that where possible.
- Games that want raw notches: set `plugin:coast:enabled = false`.

## License

MIT. See [LICENSE](LICENSE). Physics ported from [alexinslc/coast](https://github.com/alexinslc/coast).
