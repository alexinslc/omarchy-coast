#pragma once

#include <cmath>
#include <cstdint>
#include <string>
#include <string_view>

// Shared types with Mac Coast (https://github.com/alexinslc/coast).
// Physics stays independent of Hyprland so it can be tested in isolation.

enum class ScrollEasing {
    Cubic,     // Mac Coast v2: snappy ease-out tween
    Quadratic, // softer tween
    Linear,    // constant speed then stop
    Inertia,   // velocity + friction; the floaty "coast"
};

struct CoastSettings {
    static constexpr double kDefaultSpeed      = 1.0;
    static constexpr double kMinSpeed          = 0.25;
    static constexpr double kMaxSpeed          = 4.0;
    static constexpr double kDefaultSmoothness = 0.70;
    static constexpr double kMinSmoothness     = 0.20;
    static constexpr double kMaxSmoothness     = 4.00;
    static constexpr double kPixelsPerTick     = 40.0; // Mac Coast default; Wayland uses kWaylandDistance
    static constexpr double kWaylandDistance   = 22.0;
    static constexpr double kMinDistance       = 8.0;
    static constexpr double kMaxDistance       = 80.0;
    static constexpr double kWaylandSmoothness = 0.80;
    static constexpr double kMaxAcceleration   = 1.4;

    bool         enabled           = true;
    double       speed             = kDefaultSpeed;
    double       smoothness        = kDefaultSmoothness;
    double       distance          = kPixelsPerTick;
    bool         reverseVertical   = false;
    bool         reverseHorizontal = false;
    bool         touchpad          = false; // Linux: optional flick-coast after lift
    ScrollEasing easing            = ScrollEasing::Cubic;
};

inline ScrollEasing parseEasing(std::string_view value) {
    if (value == "inertia" || value == "coast" || value == "float")
        return ScrollEasing::Inertia;
    if (value == "quadratic" || value == "quad")
        return ScrollEasing::Quadratic;
    if (value == "linear")
        return ScrollEasing::Linear;
    return ScrollEasing::Cubic;
}

inline const char* easingName(ScrollEasing easing) {
    switch (easing) {
        case ScrollEasing::Inertia:   return "inertia";
        case ScrollEasing::Quadratic: return "quadratic";
        case ScrollEasing::Linear:    return "linear";
        case ScrollEasing::Cubic:     return "cubic";
    }
    return "cubic";
}

struct ScrollPhysicsConfiguration {
    double       pixelsPerTick       = CoastSettings::kPixelsPerTick;
    double       speed               = CoastSettings::kDefaultSpeed;
    double       duration            = CoastSettings::kDefaultSmoothness;
    double       maximumAcceleration = CoastSettings::kMaxAcceleration;
    ScrollEasing easing              = ScrollEasing::Cubic;

    static ScrollPhysicsConfiguration fromSettings(const CoastSettings& settings) {
        return {
            .pixelsPerTick       = settings.distance,
            .speed               = settings.speed,
            .duration            = settings.smoothness,
            .maximumAcceleration = CoastSettings::kMaxAcceleration,
            .easing              = settings.easing,
        };
    }

    double easePower() const {
        switch (easing) {
            case ScrollEasing::Linear:    return 1.0;
            case ScrollEasing::Quadratic: return 2.0;
            case ScrollEasing::Cubic:     return 3.0;
            case ScrollEasing::Inertia:   return 3.0;
        }
        return 3.0;
    }
};

struct PreciseDelta {
    double vertical   = 0;
    double horizontal = 0;

    bool isZero() const {
        return vertical == 0 && horizontal == 0;
    }
};

struct WheelImpulse {
    double verticalTicks   = 0;
    double horizontalTicks = 0;
    double timestamp       = 0;
};

struct PixelDelta {
    std::int32_t vertical   = 0;
    std::int32_t horizontal = 0;

    bool isZero() const {
        return vertical == 0 && horizontal == 0;
    }
};

inline bool inRange(double value, double min, double max) {
    return std::isfinite(value) && value >= min && value <= max;
}
