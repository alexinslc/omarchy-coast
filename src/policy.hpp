#pragma once

#include "types.hpp"

#include <cstdint>

enum class ScrollEventAction {
    PassThrough,
    PassThroughAndCancel,
    Suppress,
};

struct ScrollEventMetadata {
    bool        isContinuous         = false;
    bool        isSynthetic          = false;
    std::int32_t verticalDiscrete    = 0;
    std::int32_t horizontalDiscrete  = 0;
    double      verticalDelta        = 0;
    double      horizontalDelta      = 0;
    bool        shiftIsPressed       = false;
    double      timestamp            = 0;
};

struct ScrollEventDecision {
    ScrollEventAction action = ScrollEventAction::PassThrough;
    WheelImpulse      impulse{};
};

// Convert Hyprland axis units into Coast line ticks.
//
// Hyprland reports some wheels as ±1 line, others as value120 fragments
// that sum to 120 per detent. The accumulator is per-axis and lives in
// the plugin; this helper is pure.
double ticksFromDiscrete(std::int32_t discrete, std::int32_t& accumulator);

ScrollEventDecision decideScrollEvent(const ScrollEventMetadata& metadata, const CoastSettings& settings, std::int32_t& verticalAccum,
                                      std::int32_t& horizontalAccum);
