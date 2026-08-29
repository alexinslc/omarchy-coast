-- Coast for Omarchy / Hyprland
-- In ~/.config/hypr/autostart.lua (path must be absolute):
--
-- hl.permission("/usr/bin/hyprctl", "plugin", "allow")
-- hl.permission("/ABS/PATH/TO/omarchy-coast/coast.so", "plugin", "allow")
-- o.exec_on_start("hyprctl plugin load /ABS/PATH/TO/omarchy-coast/coast.so")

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
    },
  },
})
