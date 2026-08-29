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

Rebuild the compositor plugin after every Hyprland update. Hyprland plugins have no stable ABI. `make install` registers an Omarchy `post-update` hook that does this for you.

## Install

This repo is two things on purpose:

1. An **Omarchy shell plugin** (the bar widget). Omarchy installs those with `omarchy plugin add`.
2. A **Hyprland compositor plugin** (`coast.so`). Omarchy does not build or load `.so` files; `make install` does that.

The installer never runs plugin code — `omarchy plugin add` only clones this git repo into `~/.config/omarchy/plugins/io.github.alexinslc.coast/`. Then you build from that checkout:

```sh
omarchy plugin add https://github.com/alexinslc/omarchy-coast.git --enable
cd ~/.config/omarchy/plugins/io.github.alexinslc.coast
make
make install
```

That:

- validates the manifest the same way the shell does at load time
- puts the widget on the right side of the bar
- writes `~/.config/hypr/coast.lua` (plugin settings only)
- appends a load-on-start line to `~/.config/hypr/autostart.lua`
- installs a `post-update` hook so the next `omarchy update` rebuilds against the new Hyprland ABI

It does **not** load `coast.so` into the running compositor. Overwriting or reloading a live Hyprland plugin is how you crash the session. Load it from the bar’s **Load Coast** button, or the next Hyprland start.

Requires Hyprland development headers matching the running compositor (Omarchy currently ships Hyprland 0.56.x; headers are in the `hyprland` package).

```sh
sudo pacman -S hyprland
```

### Local checkout (this machine)

From a clone outside the plugins directory:

```sh
cd ~/Projects/omarchy-coast
make
make test
make install
```

That copies the shell plugin into `~/.config/omarchy/plugins/io.github.alexinslc.coast/` (the [hand-install path](https://omarchy.org/manual/shell-plugins/)). Do not symlink the repo into the plugins directory — Omarchy rejects symlinks inside plugin folders. `make install` unloads Coast before replacing `coast.so` so the compositor is not left mapping a deleted binary.

### Optional: hyprpm

Hyprland's plugin manager can build and pin `coast.so` instead of `hyprctl plugin load`:

```sh
hyprpm add https://github.com/alexinslc/omarchy-coast
hyprpm enable coast
hyprpm reload
```

Add `hyprpm reload -n` to `~/.config/hypr/autostart.lua` if you go this route. The bar widget still comes from `omarchy plugin add`.

## Uninstall

```sh
cd ~/.config/omarchy/plugins/io.github.alexinslc.coast
make uninstall
omarchy plugin remove io.github.alexinslc.coast
```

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

The compositor plugin runs inside Hyprland. It only inspects pointer axis events, posts synthetic high-resolution axis events, and stores no input. No network, accounts, or extra processes. The bar helper talks to `hyprctl` on the local machine only.

## Known limitations

- Hyprland plugin ABI: rebuild after compositor updates (the `post-update` hook covers `omarchy update`).
- Some mice emit continuous/pixel events; those pass through and are not smoothed, matching Mac Coast.
- Apps that count wheel *events* instead of distance can still jump. Coast emits high-res axis with no discrete line ticks to avoid that where possible.
- Games that want raw notches: set `plugin:coast:enabled = false`.

## License

MIT. See [LICENSE](LICENSE). Physics ported from [alexinslc/coast](https://github.com/alexinslc/coast).
