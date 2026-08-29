#pragma once

#include "types.hpp"

#include <vector>

class ScrollPhysicsModel {
  public:
    explicit ScrollPhysicsModel(ScrollPhysicsConfiguration configuration = {});

    bool isActive() const;
    double verticalVelocityForTesting() const;
    double horizontalVelocityForTesting() const;

    void updateConfiguration(ScrollPhysicsConfiguration configuration);
    void apply(WheelImpulse impulse);
    // Direct pixel-velocity for touchpad lift: replace axis inertia rather than
    // adding a wheel-tick impulse. Used so a flick can keep coasting after fingers up.
    void applyPixelVelocity(double verticalPxPerSec, double horizontalPxPerSec, double timestamp);
    PixelDelta advance(double timestamp);
    PreciseDelta advancePrecise(double timestamp);
    PreciseDelta takePending();
    void cancel();

  private:
    struct MotionSegment {
        double startTime       = 0;
        double duration        = 0;
        double distance        = 0;
        double easePower       = 3.0;
        double emittedPosition = 0;

        double deadline() const {
            return startTime + duration;
        }
        double position(double timestamp) const;
        double velocity(double timestamp) const;
    };

    struct AxisState {
        std::vector<MotionSegment> segments;
        double                     inertialVelocity     = 0;
        double                     fractionalRemainder  = 0;
        double                     lastImpulseTime      = 0;
        bool                       hasLastImpulseTime   = false;
        double                     lastImpulseDirection = 0;
        int                        accelerationStep     = 0;

        bool   isActive() const;
        double motionDirection() const;
        double tweenVelocity(double timestamp) const;
        void   cancel(bool clearRemainder);
    };

    static ScrollPhysicsConfiguration validated(ScrollPhysicsConfiguration value);

    bool         usingInertia() const;
    double       inertiaTau() const;
    void         applyAxis(double ticks, double timestamp, AxisState& state);
    void         applyPixelAxis(double pxPerSec, double timestamp, AxisState& state);
    void         sampleAxis(AxisState& state, double start, double end);
    std::int32_t advanceAxis(AxisState& state, double start, double end);
    double       advanceAxisPrecise(AxisState& state, double start, double end);
    double       velocityForTesting(const AxisState& state) const;

    ScrollPhysicsConfiguration m_configuration;
    AxisState                  m_vertical;
    AxisState                  m_horizontal;
    double                     m_lastUpdateTime    = 0;
    bool                       m_hasLastUpdateTime = false;

    static constexpr double kAccelerationWindow    = 0.08;
    static constexpr double kAccelerationIncrement = 0.25;
    static constexpr double kMaximumTimeStep       = 0.05;
    static constexpr double kMaximumInputTicks     = 20.0;
    static constexpr double kMaximumVelocity       = 20'000.0;
    static constexpr double kInertiaStopSpeed      = 0.45;
    static constexpr double kInertiaTauDivisor     = 2.10;
    static constexpr double kInertiaKickFraction   = 0.0;
    static constexpr int    kMaximumActiveSegments = 128;
};
