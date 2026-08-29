#include "physics.hpp"
#include "policy.hpp"

#include <cmath>
#include <cstdlib>
#include <iostream>
#include <vector>

static int g_failures = 0;

#define CHECK(cond)                                                                                                                                                          \
    do {                                                                                                                                                                     \
        if (!(cond)) {                                                                                                                                                       \
            std::cerr << "FAIL " << __FILE__ << ":" << __LINE__ << "  " << #cond << "\n";                                                                                    \
            ++g_failures;                                                                                                                                                    \
        }                                                                                                                                                                    \
    } while (0)

#define CHECK_NEAR(actual, expected, tol)                                                                                                                                    \
    do {                                                                                                                                                                     \
        const auto _a = (actual);                                                                                                                                            \
        const auto _e = (expected);                                                                                                                                          \
        if (std::abs(static_cast<double>(_a) - static_cast<double>(_e)) > (tol)) {                                                                                           \
            std::cerr << "FAIL " << __FILE__ << ":" << __LINE__ << "  " << #actual << " = " << _a << " expected " << _e << " ± " << (tol) << "\n";                            \
            ++g_failures;                                                                                                                                                    \
        }                                                                                                                                                                    \
    } while (0)

static void testPreciseAdvanceKeepsSubpixelMotion() {
    ScrollPhysicsModel model;
    model.apply(WheelImpulse{.verticalTicks = 1, .timestamp = 0});

    double emitted = 0;
    int    framesWithMotion = 0;
    for (int frame = 1; frame <= 90; ++frame) {
        const double step = model.advancePrecise(static_cast<double>(frame) / 120.0).vertical;
        emitted += step;
        if (step != 0)
            ++framesWithMotion;
    }

    CHECK_NEAR(emitted, 40, 0.01);
    CHECK(!model.isActive());
    CHECK(framesWithMotion > 40);
}

static void testOneImpulseEasesOutAndTravelsConfiguredDistance() {
    ScrollPhysicsModel model;
    model.apply(WheelImpulse{.verticalTicks = 1, .timestamp = 0});

    int              emitted = 0;
    std::vector<double> velocities;
    for (int frame = 1; frame <= 90; ++frame) {
        emitted += model.advance(static_cast<double>(frame) / 120.0).vertical;
        velocities.push_back(std::abs(model.verticalVelocityForTesting()));
    }

    CHECK_NEAR(emitted, 40, 1);
    CHECK(!model.isActive());
    for (size_t i = 1; i < velocities.size(); ++i)
        CHECK(velocities[i - 1] + 1e-9 >= velocities[i]);
}

static void testOneImpulseStopsAtConfiguredDuration() {
    ScrollPhysicsModel model;
    model.apply(WheelImpulse{.verticalTicks = 1, .timestamp = 10});
    (void)model.advance(10.699);
    CHECK(model.isActive());
    (void)model.advance(10.701);
    CHECK(!model.isActive());
}

static void testCubicEaseOutMovesMostDistanceInFirstHalf() {
    ScrollPhysicsModel model;
    model.apply(WheelImpulse{.verticalTicks = 1, .timestamp = 0});

    int emitted = 0;
    for (int frame = 1; frame <= 42; ++frame)
        emitted += model.advance(static_cast<double>(frame) / 120.0).vertical;

    CHECK_NEAR(emitted, 35, 1);
    CHECK(model.isActive());
}

static void testOverlappingImpulsesContinueExistingAnimation() {
    ScrollPhysicsModel model;
    model.apply(WheelImpulse{.verticalTicks = 1, .timestamp = 0});
    (void)model.advance(0.1);
    const double velocityBeforeSecondImpulse = model.verticalVelocityForTesting();

    model.apply(WheelImpulse{.verticalTicks = 1, .timestamp = 0.1});
    CHECK(model.verticalVelocityForTesting() > velocityBeforeSecondImpulse);
    (void)model.advance(0.701);
    CHECK(model.isActive());
    (void)model.advance(0.801);
    CHECK(!model.isActive());
}

static void testRapidSameDirectionImpulsesAcceleratePredictably() {
    ScrollPhysicsModel baseline;
    baseline.apply(WheelImpulse{.verticalTicks = 1, .timestamp = 0});
    const double firstImpulseVelocity = baseline.verticalVelocityForTesting();

    ScrollPhysicsModel accelerated;
    accelerated.apply(WheelImpulse{.verticalTicks = 1, .timestamp = 0});
    (void)accelerated.advance(0.05);
    const double decayedVelocity = accelerated.verticalVelocityForTesting();
    accelerated.apply(WheelImpulse{.verticalTicks = 1, .timestamp = 0.05});

    const double addedVelocity = accelerated.verticalVelocityForTesting() - decayedVelocity;
    CHECK_NEAR(addedVelocity / firstImpulseVelocity, 1.25, 0.001);
}

static void testAccelerationResetsOutsideWindowAndNeverExceedsMaximum() {
    ScrollPhysicsModel model;
    model.apply(WheelImpulse{.verticalTicks = 1, .timestamp = 0});
    const double baseVelocity = model.verticalVelocityForTesting();

    (void)model.advance(0.1);
    const double beforeSlowImpulse = model.verticalVelocityForTesting();
    model.apply(WheelImpulse{.verticalTicks = 1, .timestamp = 0.1});
    CHECK_NEAR(model.verticalVelocityForTesting() - beforeSlowImpulse, baseVelocity, 0.001);

    for (int index = 1; index <= 20; ++index) {
        const double time = 0.1 + static_cast<double>(index) * 0.01;
        (void)model.advance(time);
        model.apply(WheelImpulse{.verticalTicks = 1, .timestamp = time});
    }
    CHECK(model.verticalVelocityForTesting() <= 20'000);
}

static void testOppositeDirectionCancelsExistingMomentum() {
    ScrollPhysicsModel model;
    model.apply(WheelImpulse{.verticalTicks = 1, .timestamp = 0});
    CHECK(model.verticalVelocityForTesting() > 0);
    (void)model.advance(0.04);
    model.apply(WheelImpulse{.verticalTicks = -1, .timestamp = 0.04});
    CHECK(model.verticalVelocityForTesting() < 0);
}

static void testAxesRemainIndependent() {
    ScrollPhysicsModel model;
    model.apply(WheelImpulse{.verticalTicks = 1, .timestamp = 0});
    CHECK(model.verticalVelocityForTesting() > 0);
    CHECK_NEAR(model.horizontalVelocityForTesting(), 0, 0.001);

    model.apply(WheelImpulse{.horizontalTicks = -1, .timestamp = 0.02});
    CHECK(model.verticalVelocityForTesting() > 0);
    CHECK(model.horizontalVelocityForTesting() < 0);
}

static void testFractionalPixelsAccumulateAcrossImpulses() {
    ScrollPhysicsConfiguration configuration{
        .pixelsPerTick       = 0.4,
        .speed               = 1,
        .duration            = 0.2,
        .maximumAcceleration = 1,
    };
    ScrollPhysicsModel model(configuration);
    int                total = 0;

    for (int index = 0; index < 3; ++index) {
        const double start = static_cast<double>(index);
        model.apply(WheelImpulse{.verticalTicks = 1, .timestamp = start});
        for (int frame = 1; frame <= 30; ++frame)
            total += model.advance(start + static_cast<double>(frame) / 120.0).vertical;
    }

    CHECK(total == 1);
}

static void testLargeInputsAreClamped() {
    ScrollPhysicsModel huge;
    huge.apply(WheelImpulse{.verticalTicks = 10'000, .timestamp = 0});

    ScrollPhysicsModel clamped;
    clamped.apply(WheelImpulse{.verticalTicks = 20, .timestamp = 0});

    CHECK_NEAR(huge.verticalVelocityForTesting(), clamped.verticalVelocityForTesting(), 0.001);
}

static void testCancelClearsPendingMotionAndRemainder() {
    ScrollPhysicsModel model;
    model.apply(WheelImpulse{.verticalTicks = 1, .horizontalTicks = 1, .timestamp = 0});
    (void)model.advance(0.01);
    model.cancel();

    CHECK(!model.isActive());
    const auto delta = model.advance(0.02);
    CHECK(delta.vertical == 0 && delta.horizontal == 0);
    CHECK_NEAR(model.verticalVelocityForTesting(), 0, 0.001);
    CHECK_NEAR(model.horizontalVelocityForTesting(), 0, 0.001);
}

static void testLongClockGapDoesNotEmitCatchUpJump() {
    ScrollPhysicsModel model;
    model.apply(WheelImpulse{.verticalTicks = 1, .timestamp = 0});
    const auto delta = model.advance(60);
    CHECK(std::abs(delta.vertical) < 40);
    CHECK(!model.isActive());
}

static void testInertiaCoastsAndTravelsConfiguredDistance() {
    ScrollPhysicsConfiguration configuration{
        .pixelsPerTick       = 16,
        .speed               = 1,
        .duration            = 1.45,
        .maximumAcceleration = 1,
        .easing              = ScrollEasing::Inertia,
    };
    ScrollPhysicsModel model(configuration);
    model.apply(WheelImpulse{.verticalTicks = 1, .timestamp = 0});

    double emitted = 0;
    std::vector<double> speeds;
    for (int frame = 1; frame <= 1200; ++frame) {
        emitted += model.advancePrecise(static_cast<double>(frame) / 120.0).vertical;
        speeds.push_back(std::abs(model.verticalVelocityForTesting()));
    }

    CHECK_NEAR(emitted, 16, 1.5);
    CHECK(!model.isActive());
    for (size_t i = 1; i < speeds.size(); ++i) {
        if (speeds[i] == 0 && speeds[i - 1] == 0)
            continue;
        CHECK(speeds[i] <= speeds[i - 1] + 1e-9);
    }
}

static void testInertiaReverseCancelsCoast() {
    ScrollPhysicsConfiguration configuration{
        .pixelsPerTick       = 16,
        .speed               = 1,
        .duration            = 1.45,
        .maximumAcceleration = 1,
        .easing              = ScrollEasing::Inertia,
    };
    ScrollPhysicsModel model(configuration);
    model.apply(WheelImpulse{.verticalTicks = 1, .timestamp = 0});
    (void)model.advancePrecise(0.1);
    CHECK(model.verticalVelocityForTesting() > 0);
    model.apply(WheelImpulse{.verticalTicks = -1, .timestamp = 0.1});
    CHECK(model.verticalVelocityForTesting() < 0);
}

static void testTicksFromDiscrete() {
    std::int32_t accum = 0;
    CHECK_NEAR(ticksFromDiscrete(1, accum), 1, 0);
    CHECK(accum == 0);

    accum = 0;
    CHECK_NEAR(ticksFromDiscrete(15, accum), 0, 0);
    CHECK(accum == 15);
    CHECK_NEAR(ticksFromDiscrete(15, accum), 0, 0);
    CHECK_NEAR(ticksFromDiscrete(90, accum), 1, 0);
    CHECK(accum == 0);

    accum = 0;
    CHECK_NEAR(ticksFromDiscrete(40, accum), 1, 0);
    CHECK(accum == 0);

    accum = 0;
    CHECK_NEAR(ticksFromDiscrete(120, accum), 1, 0);
}

static void testPixelVelocityCoastsAfterFlick() {
    ScrollPhysicsConfiguration configuration{
        .pixelsPerTick       = 16,
        .speed               = 1,
        .duration            = 1.45,
        .maximumAcceleration = 1,
        .easing              = ScrollEasing::Inertia,
    };
    ScrollPhysicsModel model(configuration);
    model.applyPixelVelocity(800, 0, 0);
    CHECK(model.verticalVelocityForTesting() > 700);

    double emitted = 0;
    for (int frame = 1; frame <= 1200; ++frame)
        emitted += model.advancePrecise(static_cast<double>(frame) / 120.0).vertical;

    CHECK(emitted > 200);
    CHECK(!model.isActive());
}

static void testPolicyContinuousCancels() {
    CoastSettings     settings;
    std::int32_t      v = 0, h = 0;
    ScrollEventMetadata metadata{.isContinuous = true, .verticalDiscrete = 1};
    const auto          decision = decideScrollEvent(metadata, settings, v, h);
    CHECK(decision.action == ScrollEventAction::PassThroughAndCancel);
}

static void testPolicyShiftConvertsVerticalToHorizontal() {
    CoastSettings       settings;
    std::int32_t        v = 0, h = 0;
    ScrollEventMetadata metadata{.verticalDiscrete = 1, .shiftIsPressed = true};
    const auto          decision = decideScrollEvent(metadata, settings, v, h);
    CHECK(decision.action == ScrollEventAction::Suppress);
    CHECK_NEAR(decision.impulse.verticalTicks, 0, 0);
    CHECK_NEAR(decision.impulse.horizontalTicks, 1, 0);
}

int main() {
    testPreciseAdvanceKeepsSubpixelMotion();
    testOneImpulseEasesOutAndTravelsConfiguredDistance();
    testOneImpulseStopsAtConfiguredDuration();
    testCubicEaseOutMovesMostDistanceInFirstHalf();
    testOverlappingImpulsesContinueExistingAnimation();
    testRapidSameDirectionImpulsesAcceleratePredictably();
    testAccelerationResetsOutsideWindowAndNeverExceedsMaximum();
    testOppositeDirectionCancelsExistingMomentum();
    testAxesRemainIndependent();
    testFractionalPixelsAccumulateAcrossImpulses();
    testLargeInputsAreClamped();
    testCancelClearsPendingMotionAndRemainder();
    testLongClockGapDoesNotEmitCatchUpJump();
    testInertiaCoastsAndTravelsConfiguredDistance();
    testInertiaReverseCancelsCoast();
    testPixelVelocityCoastsAfterFlick();
    testTicksFromDiscrete();
    testPolicyContinuousCancels();
    testPolicyShiftConvertsVerticalToHorizontal();

    if (g_failures) {
        std::cerr << g_failures << " check(s) failed\n";
        return 1;
    }
    std::cout << "all physics tests passed\n";
    return 0;
}
