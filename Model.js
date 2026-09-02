.pragma library

function version() {
  return "0.1.3"
}

function defaults() {
  return {
    loaded: false,
    mapped: false,
    enabled: true,
    speed: 1.0,
    distance: 22.0,
    smoothness: 0.80,
    easing: "inertia",
    reverse_vertical: false,
    reverse_horizontal: false,
    touchpad: true,
    tap_to_click: true,
    error: ""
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

function clipText(value, limit) {
  var text = String(value == null ? "" : value)
  if (text.length > limit) return text.slice(0, limit)
  return text
}

function parseStatus(text) {
  var out = defaults()
  var raw = String(text || "")
  if (raw.length > 8192) {
    out.error = "Helper output was too large"
    return out
  }
  try {
    var parsed = JSON.parse(raw || "{}")
    if (parsed && typeof parsed === "object") {
      if (parsed.loaded !== undefined) out.loaded = parsed.loaded === true
      if (parsed.mapped !== undefined) out.mapped = parsed.mapped === true
      if (parsed.enabled !== undefined) out.enabled = parsed.enabled === true
      if (parsed.touchpad !== undefined) out.touchpad = parsed.touchpad === true
      if (parsed.tap_to_click !== undefined) out.tap_to_click = parsed.tap_to_click === true
      if (parsed.reverse_vertical !== undefined) out.reverse_vertical = parsed.reverse_vertical === true
      if (parsed.reverse_horizontal !== undefined) out.reverse_horizontal = parsed.reverse_horizontal === true
      if (parsed.speed !== undefined) out.speed = Number(parsed.speed)
      if (parsed.distance !== undefined) out.distance = Number(parsed.distance)
      if (parsed.smoothness !== undefined) out.smoothness = Number(parsed.smoothness)
      if (parsed.easing !== undefined) out.easing = clipText(parsed.easing, 32)
      if (parsed.error !== undefined) out.error = clipText(parsed.error, 240)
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
