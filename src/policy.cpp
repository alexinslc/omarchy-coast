#include "policy.hpp"

#include <algorithm>
#include <cmath>

double ticksFromDiscrete(std::int32_t discrete, std::int32_t& accumulator) {
    if (discrete == 0)
        return 0;

    // Classic line ticks from a notched wheel.
    if (std::abs(discrete) <= 2)
        return static_cast<double>(discrete);

    const std::int32_t sign = discrete > 0 ? 1 : -1;

    // A single event that is already a sizable fraction of a detent is one
    // notch. Waiting for 120 made some mice need ~3 clicks before anything moved.
    if (std::abs(discrete) >= 30) {
        accumulator = 0;
        if (std::abs(discrete) >= 180)
            return std::round(static_cast<double>(discrete) / 120.0);
        return static_cast<double>(sign);
    }

    // Tiny high-res fragments: one detent is 120.
    accumulator += discrete;
    double ticks = 0;
    while (std::abs(accumulator) >= 120) {
        const std::int32_t step = accumulator > 0 ? 1 : -1;
        ticks += static_cast<double>(step);
        accumulator -= step * 120;
    }
    return ticks;
}

ScrollEventDecision decideScrollEvent(const ScrollEventMetadata& metadata, const CoastSettings& settings, std::int32_t& verticalAccum, std::int32_t& horizontalAccum) {
    if (metadata.isSynthetic)
        return {.action = ScrollEventAction::PassThrough};

    if (metadata.isContinuous)
        return {.action = ScrollEventAction::PassThroughAndCancel};

    double vertical   = ticksFromDiscrete(metadata.verticalDiscrete, verticalAccum);
    double horizontal = ticksFromDiscrete(metadata.horizontalDiscrete, horizontalAccum);

    if (vertical == 0 && metadata.verticalDelta != 0 && metadata.verticalDiscrete == 0)
        vertical = std::signbit(metadata.verticalDelta) ? -1.0 : 1.0;
    if (horizontal == 0 && metadata.horizontalDelta != 0 && metadata.horizontalDiscrete == 0)
        horizontal = std::signbit(metadata.horizontalDelta) ? -1.0 : 1.0;

    if (vertical == 0 && horizontal == 0)
        return {.action = ScrollEventAction::PassThrough};

    if (metadata.shiftIsPressed && horizontal == 0 && vertical != 0) {
        horizontal = vertical;
        vertical   = 0;
    }

    if (settings.reverseVertical)
        vertical = -vertical;
    if (settings.reverseHorizontal)
        horizontal = -horizontal;

    vertical   = std::clamp(vertical, -20.0, 20.0);
    horizontal = std::clamp(horizontal, -20.0, 20.0);

    return {
        .action  = ScrollEventAction::Suppress,
        .impulse = WheelImpulse{.verticalTicks = vertical, .horizontalTicks = horizontal, .timestamp = metadata.timestamp},
    };
}
