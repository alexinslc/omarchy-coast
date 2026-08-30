# Coast for Omarchy

**Smooth mouse-wheel scrolling for Hyprland.**
Turn every wheel tick into a fluid, adjustable glide—without changing the feel of your touchpad.

This is the Linux compositor plugin for [Coast](https://github.com/alexinslc/coast), the macOS menu-bar app. Same physics, same defaults, same exclusions: no auto-scroll, no button remaps, no helpers.

## What it does

Discrete mouse-wheel ticks become inertial glides (velocity plus friction). Repeated ticks add speed. Reverse ticks apply opposite velocity. Two-finger touchpad motion stays 1:1 while fingers are down; after a flick, Coast keeps gliding (off on Mac, where the trackpad already does this). Pixel-based mice still pass through.

Wayland defaults use inertial coasting (velocity + friction). `cubic` is the Mac Coast tween if you want that instead.

| Setting | Default | Range |
|---|---:|---|
| Distance | 22 axis units / tick | 8–80 |
| Speed | 1.0× | 0.25–4.0 |
| Smoothness | 0.80 s | 0.20–4.00 |
| Easing | `inertia` | `inertia`, `cubic`, `quadratic`, `linear` |
| Reverse vertical / horizontal | off | bool |
| Touchpad | on | bool |

## Install

```sh
omarchy plugin add https://github.com/alexinslc/omarchy-coast.git --enable
~/.config/omarchy/plugins/io.github.alexinslc.coast/install.sh
```

The first command clones the bar widget. The second compiles `coast.so` in your terminal (not inside the bar) and loads it into Hyprland. After that it starts with the session.

`install.sh` also writes `~/.config/hypr/coast.lua`, a `require("hypr.coast")` line in `input.lua`, an autostart load, and an Omarchy `post-update` rebuild hook. Running it is consent for those writes.

Headers ship in the `hyprland` package on Omarchy. If compile fails, you will see the compiler output in that terminal.

### Uninstall

```sh
omarchy plugin remove io.github.alexinslc.coast
```

### Developing from this checkout

```sh
make test
make install
```

`make install` copies the widget into `~/.config/omarchy/plugins/io.github.alexinslc.coast/` and unloads Coast before replacing `coast.so`. Do not symlink the repo into the plugins directory. Omarchy rejects those.

### Optional: hyprpm

If you already use Hyprland's plugin manager for the `.so`:

```sh
hyprpm add https://github.com/alexinslc/omarchy-coast
hyprpm enable coast
hyprpm reload
```

The bar widget still comes from `omarchy plugin add`.

## Configure

Click the mouse icon on the bar, or edit `~/.config/hypr/coast.lua` (also valid in `hyprland.lua` / `input.lua`):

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
      touchpad = true,
    },
  },
})
```

Hyprland reloads config on save. Changing Coast settings cancels any glide already in flight, same as the Mac app.

Move the widget with:

```sh
omarchy bar move io.github.alexinslc.coast --section right
```

## Develop

`manifest.json` must stay at the repository root. That is what `omarchy plugin add` and `omarchy plugin validate` look for:

```sh
omarchy plugin validate .
make test
```

The bar widget is a `bar-widget` whose nested settings panel is loaded by `BarWidget.qml`, matching the built-in clock. Do not declare a separate `panel` kind for that popup.

## Privacy

The compositor plugin runs inside Hyprland. It only inspects pointer axis events, posts synthetic high-resolution axis events, and stores no input. No network, accounts, or extra processes. The bar helper talks to `hyprctl` on the local machine only. See [SECURITY.md](SECURITY.md).

## Known limitations

- Hyprland plugin ABI: rebuild after compositor updates (the `post-update` hook covers `omarchy update`).
- Some mice emit continuous/pixel events; those pass through and are not smoothed, matching Mac Coast.
- Apps that count wheel *events* instead of distance can still jump. Coast emits high-res axis with no discrete line ticks to avoid that where possible.
- Games that want raw notches: set `plugin:coast:enabled = false`.

## License

MIT. See [LICENSE](LICENSE). Physics ported from [alexinslc/coast](https://github.com/alexinslc/coast).
