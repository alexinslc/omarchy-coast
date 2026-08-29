#include <hyprland/src/plugins/PluginAPI.hpp>
#include <hyprland/src/Compositor.hpp>
#include <hyprland/src/config/values/ConfigValues.hpp>
#include <hyprland/src/devices/IKeyboard.hpp>
#include <hyprland/src/event/EventBus.hpp>
#include <hyprland/src/helpers/time/Time.hpp>
#include <hyprland/src/managers/SeatManager.hpp>
#include <hyprland/src/managers/input/InputManager.hpp>

#include "physics.hpp"
#include "policy.hpp"

#include <wayland-server.h>
#include <wayland-server-protocol.h>

#include <cmath>
#include <memory>

HANDLE PHANDLE = nullptr;

namespace {

double nowSeconds() {
    return static_cast<double>(Time::millis(Time::steadyNow())) / 1000.0;
}

uint32_t nowMillis() {
    return static_cast<uint32_t>(Time::millis(Time::steadyNow()));
}

bool isContinuous(const IPointer::SAxisEvent& event) {
    if (event.source == WL_POINTER_AXIS_SOURCE_FINGER)
        return true;
    if (event.source == WL_POINTER_AXIS_SOURCE_CONTINUOUS)
        return true;
    if (!event.mouse && event.source != WL_POINTER_AXIS_SOURCE_WHEEL)
        return true;
    return false;
}

class CCoast {
  public:
    void init() {
        m_enabled = makeShared<Config::Values::CBoolValue>("plugin:coast:enabled", "Enable Coast wheel smoothing", true);
        m_speed   = makeShared<Config::Values::CFloatValue>("plugin:coast:speed", "Scroll distance multiplier (0.25-4.0)", 1.F,
                                                            Config::Values::SFloatValueOptions{.min = 0.25F, .max = 4.F});
        m_smoothness = makeShared<Config::Values::CFloatValue>("plugin:coast:smoothness", "How long a tick keeps coasting, in seconds (0.20-4.00)",
                                                              static_cast<float>(CoastSettings::kWaylandSmoothness),
                                                              Config::Values::SFloatValueOptions{.min = 0.20F, .max = 4.00F});
        m_distance   = makeShared<Config::Values::CFloatValue>("plugin:coast:distance", "Wayland axis units per wheel tick (8-80)",
                                                              static_cast<float>(CoastSettings::kWaylandDistance),
                                                              Config::Values::SFloatValueOptions{.min = 8.F, .max = 80.F});
        m_easing     = makeShared<Config::Values::CStringValue>("plugin:coast:easing", "inertia (floaty), cubic (Mac Coast), quadratic, or linear", "inertia");
        m_reverseVertical =
            makeShared<Config::Values::CBoolValue>("plugin:coast:reverse_vertical", "Invert vertical wheel direction", false);
        m_reverseHorizontal =
            makeShared<Config::Values::CBoolValue>("plugin:coast:reverse_horizontal", "Invert horizontal wheel direction", false);

        HyprlandAPI::addConfigValueV2(PHANDLE, m_enabled);
        HyprlandAPI::addConfigValueV2(PHANDLE, m_speed);
        HyprlandAPI::addConfigValueV2(PHANDLE, m_smoothness);
        HyprlandAPI::addConfigValueV2(PHANDLE, m_distance);
        HyprlandAPI::addConfigValueV2(PHANDLE, m_easing);
        HyprlandAPI::addConfigValueV2(PHANDLE, m_reverseVertical);
        HyprlandAPI::addConfigValueV2(PHANDLE, m_reverseHorizontal);

        m_axisListener = Event::bus()->m_events.input.mouse.axis.listen([this](const IPointer::SAxisEvent& event, Event::SCallbackInfo& info) { onAxis(event, info); });
        m_reloadListener = Event::bus()->m_events.config.reloaded.listen([this] { onConfigReloaded(); });

        if (g_pCompositor && g_pCompositor->m_wlEventLoop) {
            m_timer = wl_event_loop_add_timer(g_pCompositor->m_wlEventLoop, [](void* data) -> int {
                auto* self = static_cast<CCoast*>(data);
                self->onTick();
                if (self->m_model.isActive())
                    wl_event_source_timer_update(self->m_timer, 8);
                return 0;
            }, this);
        }

        HyprlandAPI::reloadConfig();
        applySettingsToModel();
    }

    void shutdown() {
        m_model.cancel();
        if (m_timer) {
            wl_event_source_remove(m_timer);
            m_timer = nullptr;
        }
        m_axisListener.reset();
        m_reloadListener.reset();
    }

  private:
    CoastSettings settingsFromConfig() const {
        CoastSettings settings;
        settings.enabled           = m_enabled && m_enabled->value();
        settings.speed             = m_speed ? static_cast<double>(m_speed->value()) : CoastSettings::kDefaultSpeed;
        settings.smoothness        = m_smoothness ? static_cast<double>(m_smoothness->value()) : CoastSettings::kWaylandSmoothness;
        settings.distance          = m_distance ? static_cast<double>(m_distance->value()) : CoastSettings::kWaylandDistance;
        settings.easing            = m_easing ? parseEasing(m_easing->value()) : ScrollEasing::Inertia;
        settings.reverseVertical   = m_reverseVertical && m_reverseVertical->value();
        settings.reverseHorizontal = m_reverseHorizontal && m_reverseHorizontal->value();
        return settings;
    }

    void applySettingsToModel() {
        m_model.updateConfiguration(ScrollPhysicsConfiguration::fromSettings(settingsFromConfig()));
    }

    void onConfigReloaded() {
        applySettingsToModel();
    }

    void onAxis(const IPointer::SAxisEvent& event, Event::SCallbackInfo& info) {
        if (m_emitting)
            return;

        const auto settings = settingsFromConfig();
        if (!settings.enabled)
            return;

        ScrollEventMetadata metadata;
        metadata.isSynthetic  = false;
        metadata.isContinuous = isContinuous(event);
        metadata.shiftIsPressed = g_pInputManager && (g_pInputManager->getModsFromAllKBs() & HL_MODIFIER_SHIFT);
        metadata.timestamp      = nowSeconds();

        if (event.axis == WL_POINTER_AXIS_VERTICAL_SCROLL) {
            metadata.verticalDiscrete = event.deltaDiscrete;
            metadata.verticalDelta    = event.delta;
        } else {
            metadata.horizontalDiscrete = event.deltaDiscrete;
            metadata.horizontalDelta    = event.delta;
        }

        const auto decision = decideScrollEvent(metadata, settings, m_verticalAccum, m_horizontalAccum);
        if (decision.action == ScrollEventAction::PassThrough)
            return;
        if (decision.action == ScrollEventAction::PassThroughAndCancel) {
            m_model.cancel();
            return;
        }

        info.cancelled = true;
        emit(m_model.advancePrecise(decision.impulse.timestamp));
        m_model.apply(decision.impulse);
        if (m_timer)
            wl_event_source_timer_update(m_timer, 1);
    }

    void onTick() {
        if (!m_model.isActive())
            return;
        emit(m_model.advancePrecise(nowSeconds()));
    }

    void emit(PreciseDelta delta) {
        if (delta.isZero() || !g_pSeatManager)
            return;

        m_emitting            = true;
        const uint32_t timeMs = nowMillis();

        auto send = [&](wl_pointer_axis axis, double amount) {
            if (amount == 0)
                return;
            // Chromium treats integer wheel deltas as physical notches. Keep
            // synthetic motion non-integral and omit value120 so it stays a glide.
            if (std::abs(amount - std::round(amount)) < 0.001)
                amount += std::copysign(0.07, amount);
            g_pSeatManager->sendPointerAxis(timeMs, axis, amount, 0, 0, WL_POINTER_AXIS_SOURCE_CONTINUOUS,
                                            WL_POINTER_AXIS_RELATIVE_DIRECTION_IDENTICAL);
        };

        send(WL_POINTER_AXIS_VERTICAL_SCROLL, delta.vertical);
        send(WL_POINTER_AXIS_HORIZONTAL_SCROLL, delta.horizontal);
        g_pSeatManager->sendPointerFrame();
        m_emitting = false;
    }

    ScrollPhysicsModel                         m_model;
    SP<Config::Values::CBoolValue>             m_enabled;
    SP<Config::Values::CFloatValue>            m_speed;
    SP<Config::Values::CFloatValue>            m_smoothness;
    SP<Config::Values::CFloatValue>            m_distance;
    SP<Config::Values::CStringValue>           m_easing;
    SP<Config::Values::CBoolValue>             m_reverseVertical;
    SP<Config::Values::CBoolValue>             m_reverseHorizontal;
    CHyprSignalListener                        m_axisListener;
    CHyprSignalListener                        m_reloadListener;
    wl_event_source*                           m_timer = nullptr;
    std::int32_t                               m_verticalAccum   = 0;
    std::int32_t                               m_horizontalAccum = 0;
    bool                                       m_emitting        = false;
};

UP<CCoast> g_coast;

} // namespace

APICALL EXPORT std::string PLUGIN_API_VERSION() {
    return HYPRLAND_API_VERSION;
}

APICALL EXPORT PLUGIN_DESCRIPTION_INFO PLUGIN_INIT(HANDLE handle) {
    PHANDLE = handle;

    const std::string HASH        = __hyprland_api_get_hash();
    const std::string CLIENT_HASH = __hyprland_api_get_client_hash();
    if (HASH != CLIENT_HASH) {
        HyprlandAPI::addNotification(PHANDLE, "[coast] Version mismatch: rebuild against this Hyprland", CHyprColor{1.0, 0.2, 0.2, 1.0}, 5000);
        throw std::runtime_error("[coast] Version mismatch");
    }

    g_coast = makeUnique<CCoast>();
    g_coast->init();

    HyprlandAPI::addNotification(PHANDLE, "[coast] Wheel ticks will coast", CHyprColor{0.38, 0.41, 1.0, 1.0}, 2500);

    return {"coast", "Smooth mouse-wheel scrolling for Omarchy / Hyprland", "alexinslc", "0.1.0"};
}

APICALL EXPORT void PLUGIN_EXIT() {
    if (g_coast)
        g_coast->shutdown();
    g_coast.reset();
}
