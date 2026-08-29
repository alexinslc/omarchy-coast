#include "physics.hpp"

#include <algorithm>
#include <cmath>
#include <cstdint>

double ScrollPhysicsModel::MotionSegment::position(double timestamp) const {
    const double progress  = std::min(std::max((timestamp - startTime) / duration, 0.0), 1.0);
    const double remaining = 1.0 - progress;
    return distance * (1.0 - std::pow(remaining, easePower));
}

double ScrollPhysicsModel::MotionSegment::velocity(double timestamp) const {
    if (timestamp < startTime || timestamp >= deadline())
        return 0;
    const double progress  = (timestamp - startTime) / duration;
    const double remaining = 1.0 - progress;
    return distance * easePower * std::pow(remaining, easePower - 1.0) / duration;
}

bool ScrollPhysicsModel::AxisState::isActive() const {
    return !segments.empty() || std::abs(inertialVelocity) > kInertiaStopSpeed;
}

double ScrollPhysicsModel::AxisState::motionDirection() const {
    if (std::abs(inertialVelocity) > kInertiaStopSpeed)
        return inertialVelocity > 0 ? 1.0 : -1.0;
    if (segments.empty())
        return 0;
    const double distance = segments.back().distance;
    if (distance == 0)
        return 0;
    return std::signbit(distance) ? -1.0 : 1.0;
}

double ScrollPhysicsModel::AxisState::tweenVelocity(double timestamp) const {
    double total = 0;
    for (const auto& segment : segments)
        total += segment.velocity(timestamp);
    return total;
}

void ScrollPhysicsModel::AxisState::cancel(bool clearRemainder) {
    segments.clear();
    inertialVelocity     = 0;
    hasLastImpulseTime   = false;
    lastImpulseTime      = 0;
    lastImpulseDirection = 0;
    accelerationStep     = 0;
    if (clearRemainder)
        fractionalRemainder = 0;
}

ScrollPhysicsModel::ScrollPhysicsModel(ScrollPhysicsConfiguration configuration) : m_configuration(validated(configuration)) {}

bool ScrollPhysicsModel::isActive() const {
    return m_vertical.isActive() || m_horizontal.isActive();
}

double ScrollPhysicsModel::verticalVelocityForTesting() const {
    return velocityForTesting(m_vertical);
}

double ScrollPhysicsModel::horizontalVelocityForTesting() const {
    return velocityForTesting(m_horizontal);
}

void ScrollPhysicsModel::updateConfiguration(ScrollPhysicsConfiguration configuration) {
    m_configuration = validated(configuration);
    cancel();
}

void ScrollPhysicsModel::apply(WheelImpulse impulse) {
    const double effectiveTimestamp = m_hasLastUpdateTime ? std::max(impulse.timestamp, m_lastUpdateTime) : impulse.timestamp;
    if (!m_hasLastUpdateTime) {
        m_lastUpdateTime    = effectiveTimestamp;
        m_hasLastUpdateTime = true;
    }
    applyAxis(impulse.verticalTicks, effectiveTimestamp, m_vertical);
    applyAxis(impulse.horizontalTicks, effectiveTimestamp, m_horizontal);
}

void ScrollPhysicsModel::applyPixelVelocity(double verticalPxPerSec, double horizontalPxPerSec, double timestamp) {
    const double effectiveTimestamp = m_hasLastUpdateTime ? std::max(timestamp, m_lastUpdateTime) : timestamp;
    if (!m_hasLastUpdateTime) {
        m_lastUpdateTime    = effectiveTimestamp;
        m_hasLastUpdateTime = true;
    }
    applyPixelAxis(verticalPxPerSec, effectiveTimestamp, m_vertical);
    applyPixelAxis(horizontalPxPerSec, effectiveTimestamp, m_horizontal);
}

PixelDelta ScrollPhysicsModel::advance(double timestamp) {
    if (!m_hasLastUpdateTime) {
        m_lastUpdateTime    = timestamp;
        m_hasLastUpdateTime = true;
        return {};
    }
    if (timestamp < m_lastUpdateTime)
        return {};

    const double previous   = m_lastUpdateTime;
    const auto   vertical   = advanceAxis(m_vertical, previous, timestamp);
    const auto   horizontal = advanceAxis(m_horizontal, previous, timestamp);
    m_lastUpdateTime        = timestamp;
    return {.vertical = vertical, .horizontal = horizontal};
}

PreciseDelta ScrollPhysicsModel::advancePrecise(double timestamp) {
    if (!m_hasLastUpdateTime) {
        m_lastUpdateTime    = timestamp;
        m_hasLastUpdateTime = true;
        return {};
    }
    if (timestamp < m_lastUpdateTime)
        return {};

    const double previous   = m_lastUpdateTime;
    const auto   vertical   = advanceAxisPrecise(m_vertical, previous, timestamp);
    const auto   horizontal = advanceAxisPrecise(m_horizontal, previous, timestamp);
    m_lastUpdateTime        = timestamp;
    return {.vertical = vertical, .horizontal = horizontal};
}

PreciseDelta ScrollPhysicsModel::takePending() {
    PreciseDelta out{
        .vertical   = m_vertical.fractionalRemainder,
        .horizontal = m_horizontal.fractionalRemainder,
    };
    m_vertical.fractionalRemainder   = 0;
    m_horizontal.fractionalRemainder = 0;
    return out;
}

void ScrollPhysicsModel::cancel() {
    m_vertical.cancel(true);
    m_horizontal.cancel(true);
    m_hasLastUpdateTime = false;
    m_lastUpdateTime    = 0;
}

bool ScrollPhysicsModel::usingInertia() const {
    return m_configuration.easing == ScrollEasing::Inertia;
}

double ScrollPhysicsModel::inertiaTau() const {
    return std::max(0.08, m_configuration.duration / kInertiaTauDivisor);
}

void ScrollPhysicsModel::applyAxis(double ticks, double timestamp, AxisState& state) {
    if (!std::isfinite(ticks) || ticks == 0)
        return;

    const double safeTicks = std::min(std::max(ticks, -kMaximumInputTicks), kMaximumInputTicks);
    const double direction = std::signbit(safeTicks) ? -1.0 : 1.0;

    if (!usingInertia() && state.motionDirection() != 0 && state.motionDirection() != direction)
        state.cancel(true);

    if (state.lastImpulseDirection == direction && state.hasLastImpulseTime && timestamp >= state.lastImpulseTime &&
        timestamp - state.lastImpulseTime <= kAccelerationWindow)
        state.accelerationStep += 1;
    else
        state.accelerationStep = 0;

    const double acceleration = std::min(m_configuration.maximumAcceleration, 1.0 + static_cast<double>(state.accelerationStep) * kAccelerationIncrement);
    double       distance     = safeTicks * m_configuration.pixelsPerTick * m_configuration.speed * acceleration;

    if (usingInertia()) {
        const double tau  = inertiaTau();
        const double kick = distance * kInertiaKickFraction;
        state.fractionalRemainder += kick;
        double       deltaV    = (distance - kick) / tau;
        const double existing  = std::abs(state.inertialVelocity);
        const double available = std::max(0.0, kMaximumVelocity - existing);
        if (std::abs(deltaV) > available && available >= 0)
            deltaV = std::copysign(available, deltaV);
        state.inertialVelocity += deltaV;
    } else {
        state.inertialVelocity = 0;
        const double existingVelocity  = std::abs(state.tweenVelocity(timestamp));
        const double requestedVelocity = std::abs(m_configuration.easePower() * distance / m_configuration.duration);
        const double availableVelocity = std::max(0.0, kMaximumVelocity - existingVelocity);
        if (requestedVelocity > availableVelocity && requestedVelocity > 0)
            distance *= availableVelocity / requestedVelocity;

        if (distance != 0) {
            if (static_cast<int>(state.segments.size()) >= kMaximumActiveSegments) {
                double remainingDistance = 0;
                for (const auto& segment : state.segments)
                    remainingDistance += segment.distance - segment.emittedPosition;
                const double maximumDistance = kMaximumVelocity * m_configuration.duration / m_configuration.easePower();
                distance                     = std::min(std::max(remainingDistance + distance, -maximumDistance), maximumDistance);
                state.segments.clear();
            }
            state.segments.push_back(MotionSegment{
                .startTime = timestamp,
                .duration  = m_configuration.duration,
                .distance  = distance,
                .easePower = m_configuration.easePower(),
            });
        }
    }

    state.lastImpulseTime      = timestamp;
    state.hasLastImpulseTime   = true;
    state.lastImpulseDirection = direction;
}

void ScrollPhysicsModel::applyPixelAxis(double pxPerSec, double timestamp, AxisState& state) {
    if (!std::isfinite(pxPerSec))
        return;

    state.segments.clear();
    state.accelerationStep = 0;

    if (std::abs(pxPerSec) < kInertiaStopSpeed) {
        state.inertialVelocity = 0;
        return;
    }

    const double direction = pxPerSec > 0 ? 1.0 : -1.0;
    state.inertialVelocity     = std::clamp(pxPerSec, -kMaximumVelocity, kMaximumVelocity);
    state.lastImpulseTime      = timestamp;
    state.hasLastImpulseTime   = true;
    state.lastImpulseDirection = direction;
}

void ScrollPhysicsModel::sampleAxis(AxisState& state, double start, double end) {
    if (!state.isActive())
        return;

    const double sampleTime = std::min(end, start + kMaximumTimeStep);
    const double dt         = sampleTime - start;
    if (dt <= 0)
        return;

    if (usingInertia() || std::abs(state.inertialVelocity) > kInertiaStopSpeed) {
        const double tau   = inertiaTau();
        const double decay = std::exp(-dt / tau);
        state.fractionalRemainder += state.inertialVelocity * tau * (1.0 - decay);
        state.inertialVelocity *= decay;
        if (std::abs(state.inertialVelocity) <= kInertiaStopSpeed)
            state.inertialVelocity = 0;
        if (usingInertia())
            return;
    }

    for (auto& segment : state.segments) {
        const double position = segment.position(sampleTime);
        state.fractionalRemainder += position - segment.emittedPosition;
        segment.emittedPosition = position;
    }

    state.segments.erase(std::remove_if(state.segments.begin(), state.segments.end(), [end](const MotionSegment& segment) { return end >= segment.deadline(); }),
                         state.segments.end());
}

std::int32_t ScrollPhysicsModel::advanceAxis(AxisState& state, double start, double end) {
    sampleAxis(state, start, end);
    const double wholePixels = std::trunc(state.fractionalRemainder);
    const double safePixels  = std::min(std::max(wholePixels, static_cast<double>(INT32_MIN)), static_cast<double>(INT32_MAX));
    state.fractionalRemainder -= safePixels;
    return static_cast<std::int32_t>(safePixels);
}

double ScrollPhysicsModel::advanceAxisPrecise(AxisState& state, double start, double end) {
    sampleAxis(state, start, end);
    const double out          = state.fractionalRemainder;
    state.fractionalRemainder = 0;
    return out;
}

double ScrollPhysicsModel::velocityForTesting(const AxisState& state) const {
    if (usingInertia() || std::abs(state.inertialVelocity) > kInertiaStopSpeed)
        return state.inertialVelocity;
    const double timestamp = std::max(m_hasLastUpdateTime ? m_lastUpdateTime : 0.0, state.hasLastImpulseTime ? state.lastImpulseTime : 0.0);
    return state.tweenVelocity(timestamp);
}

ScrollPhysicsConfiguration ScrollPhysicsModel::validated(ScrollPhysicsConfiguration value) {
    ScrollPhysicsConfiguration defaults{};
    if (!std::isfinite(value.pixelsPerTick) || value.pixelsPerTick <= 0)
        value.pixelsPerTick = defaults.pixelsPerTick;
    if (!inRange(value.speed, CoastSettings::kMinSpeed, CoastSettings::kMaxSpeed))
        value.speed = defaults.speed;
    if (!inRange(value.duration, CoastSettings::kMinSmoothness, CoastSettings::kMaxSmoothness))
        value.duration = defaults.duration;
    if (!std::isfinite(value.maximumAcceleration) || value.maximumAcceleration < 1)
        value.maximumAcceleration = defaults.maximumAcceleration;
    else
        value.maximumAcceleration = std::min(value.maximumAcceleration, CoastSettings::kMaxAcceleration);
    return value;
}
