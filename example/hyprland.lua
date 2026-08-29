-- Equivalent Coast settings. `make install` writes this to
-- ~/.config/hypr/coast.lua and adds require("hypr.coast") to input.lua.
-- Plugin load belongs in autostart.lua (hyprland.start only), not here.

hl.config({
  plugin = {
    coast = {
      enabled = true,
      -- Distance multiplier (0.25-4.0).
      speed = 1.0,
      -- Axis units per tick. Linux detents are ~15; Mac Coast used 40 px.
      distance = 22.0,
      -- How long a tick keeps moving (0.20-4.00). Higher is floatier.
      smoothness = 0.80,
      -- inertia = floaty coast (default). cubic = Mac Coast. quadratic / linear = tweens.
      easing = "inertia",
      reverse_vertical = false,
      reverse_horizontal = false,
      -- After a two-finger flick, keep gliding. Live motion stays 1:1.
      touchpad = true,
    },
  },
})
