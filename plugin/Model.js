.pragma library

function defaults() {
  return {
    loaded: false,
    enabled: true,
    speed: 1.0,
    distance: 22.0,
    smoothness: 0.80,
    easing: "inertia",
    reverse_vertical: false,
    reverse_horizontal: false
  }
}

function easingOptions() {
  return [
    { value: "inertia", label: "Inertia" },
    { value: "cubic", label: "Cubic" },
    { value: "quadratic", label: "Quadratic" },
    { value: "linear", label: "Linear" }
  ]
}

function parseStatus(text) {
  var out = defaults()
  try {
    var parsed = JSON.parse(String(text || "{}"))
    if (parsed && typeof parsed === "object") {
      for (var key in out) {
        if (parsed[key] !== undefined) out[key] = parsed[key]
      }
    }
  } catch (e) {}
  return out
}

function formatSmoothness(value) {
  return Number(value).toFixed(2) + " s"
}

function formatDistance(value) {
  return String(Math.round(Number(value)))
}

function formatSpeed(value) {
  return Number(value).toFixed(2) + "×"
}

function pluginPath(home) {
  return String(home || "") + "/Projects/omarchy-coast/coast.so"
}
