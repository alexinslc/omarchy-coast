import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Ui
import "Model.js" as Model

Panel {
  id: root
  moduleName: "io.github.alexinslc.coast"
  ipcTarget: "io.github.alexinslc.coast"
  manageIpc: false

  property var anchorItem: null
  property var hostWidget: null
  readonly property var barIdentity: hostWidget || root

  property bool coastLoaded: false
  property bool coastMapped: false
  property bool coastEnabled: true
  property real coastSpeed: 1.0
  property real coastDistance: 22.0
  property real coastSmoothness: 0.80
  property string coastEasing: "inertia"
  property bool coastTouchpad: true
  property string coastError: ""
  property bool applying: false
  property bool installStarted: false

  readonly property string settingsBin: {
    var url = Qt.resolvedUrl("bin/coast-settings")
    return String(url).replace(/^file:\/\//, "")
  }

  readonly property string installScript: root.settingsBin.replace(/\/bin\/coast-settings$/, "/install.sh")

  readonly property color contentForeground: bar ? bar.foreground : Color.foreground
  readonly property color contentMuted: Color.muted
  readonly property string contentFontFamily: bar ? bar.fontFamily : Style.font.family

  function open() {
    root.controller.show()
    root.refresh()
  }

  function close() {
    root.controller.hide()
  }

  function toggle() {
    if (root.opened) root.close()
    else root.open()
  }

  function switchPanel(direction) {
    if (root.bar && typeof root.bar.switchPanelFrom === "function")
      return root.bar.switchPanelFrom(root.barIdentity, direction)
    return false
  }

  function refresh() {
    if (!statusProc.running) statusProc.running = true
  }

  function applyStatus(text) {
    var parsed = Model.parseStatus(text)
    root.coastLoaded = parsed.loaded === true
    root.coastMapped = parsed.mapped === true
    root.coastEnabled = parsed.enabled === true
    root.coastSpeed = Number(parsed.speed)
    root.coastDistance = Number(parsed.distance)
    root.coastSmoothness = Number(parsed.smoothness)
    root.coastEasing = String(parsed.easing || "inertia")
    root.coastTouchpad = parsed.touchpad === true
    root.coastError = String(parsed.error || "")
    if (root.coastLoaded) root.installStarted = false
  }

  function runSettings(args) {
    settingsProc.command = [root.settingsBin].concat(args)
    settingsProc.running = true
  }

  function startInstall() {
    root.installStarted = true
    root.coastError = ""
    Util.execArgv(["omarchy-launch-terminal", root.installScript])
  }

  Component.onCompleted: root.refresh()

  function setKey(key, value) {
    root.applying = true
    runSettings(["set", key, String(value)])
  }

  Process {
    id: statusProc
    command: [root.settingsBin, "status"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: root.applyStatus(text)
    }
  }

  Process {
    id: settingsProc
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        root.applying = false
        root.applyStatus(text)
      }
    }
    onExited: function() { root.applying = false }
  }

  Timer {
    interval: 1500
    repeat: true
    running: root.opened && !root.coastLoaded
    onTriggered: root.refresh()
  }

  KeyboardPanel {
    id: panel
    anchorItem: root.anchorItem
    owner: root.barIdentity
    bar: root.bar
    open: root.opened
    focusTarget: keyCatcher
    contentWidth: panel.fittedContentWidth(Style.space(320))
    contentHeight: panel.fittedContentHeight(content.implicitHeight)

    PanelKeyCatcher {
      id: keyCatcher
      anchors.fill: parent
      blocked: easingDropdown.popupOpen
      onCloseRequested: root.close()
      onTabRequested: function(direction) { root.switchPanel(direction) }

      Column {
        id: content
        width: parent.width
        spacing: Style.space(10)

        Text {
          width: parent.width
          text: "Coast"
          color: root.contentForeground
          font.family: root.contentFontFamily
          font.pixelSize: Style.font.subtitle
          font.bold: true
        }

        Column {
          width: parent.width
          spacing: Style.space(10)
          visible: !root.coastLoaded

          Text {
            width: parent.width
            text: "Install compiles a small Hyprland plugin for this compositor, loads it, and starts it with your session. The build runs in a visible terminal. No network, no sudo. Remove later with omarchy plugin remove."
            color: root.contentMuted
            font.family: root.contentFontFamily
            font.pixelSize: Style.font.caption
            wrapMode: Text.WordWrap
          }

          Text {
            width: parent.width
            visible: root.coastMapped && !root.coastLoaded
            text: "A previous Coast plugin is still in Hyprland. Install replaces it."
            color: root.contentMuted
            font.family: root.contentFontFamily
            font.pixelSize: Style.font.caption
            wrapMode: Text.WordWrap
          }

          Text {
            width: parent.width
            visible: root.installStarted && root.coastError.length === 0
            text: "Building in a terminal. This panel updates when Coast is loaded."
            color: root.contentMuted
            font.family: root.contentFontFamily
            font.pixelSize: Style.font.caption
            wrapMode: Text.WordWrap
          }

          Text {
            width: parent.width
            visible: root.coastError.length > 0
            text: root.coastError
            color: root.contentMuted
            font.family: root.contentFontFamily
            font.pixelSize: Style.font.caption
            wrapMode: Text.WordWrap
          }

          Button {
            width: parent.width
            text: root.installStarted ? "Install again" : "Install"
            foreground: root.contentForeground
            fontFamily: root.contentFontFamily
            enabled: !root.applying
            onClicked: root.startInstall()
          }
        }

        Column {
          width: parent.width
          spacing: Style.space(10)
          visible: root.coastLoaded

          Toggle {
            width: parent.width
            label: "Enabled"
            description: "Smooth discrete mouse-wheel ticks"
            checked: root.coastEnabled
            foreground: root.contentForeground
            onClicked: root.setKey("enabled", !root.coastEnabled)
          }

          Toggle {
            width: parent.width
            label: "Touchpad"
            description: "Keep gliding after a two-finger flick"
            checked: root.coastTouchpad
            foreground: root.contentForeground
            enabled: root.coastEnabled
            onClicked: root.setKey("touchpad", !root.coastTouchpad)
          }

          Column {
            width: parent.width
            spacing: Style.space(4)
            opacity: root.coastEnabled ? 1 : 0.45

            Text {
              text: "Smoothness · " + Model.formatSmoothness(smoothnessSlider.dragging ? smoothnessSlider.liveValue : root.coastSmoothness)
              color: root.contentMuted
              font.family: root.contentFontFamily
              font.pixelSize: Style.font.caption
              font.bold: true
            }

            PanelSlider {
              id: smoothnessSlider
              width: parent.width
              bar: root.bar
              minimum: 0.20
              maximum: 4.00
              step: 0.05
              value: root.coastSmoothness
              enabled: root.coastEnabled
              onMoved: function(v) { root.coastSmoothness = v }
              onReleased: function(v) { root.setKey("smoothness", v.toFixed(2)) }
            }
          }

          Column {
            width: parent.width
            spacing: Style.space(4)
            opacity: root.coastEnabled ? 1 : 0.45

            Text {
              text: "Distance · " + Model.formatDistance(distanceSlider.dragging ? distanceSlider.liveValue : root.coastDistance)
              color: root.contentMuted
              font.family: root.contentFontFamily
              font.pixelSize: Style.font.caption
              font.bold: true
            }

            PanelSlider {
              id: distanceSlider
              width: parent.width
              bar: root.bar
              minimum: 8
              maximum: 80
              step: 1
              integer: true
              value: root.coastDistance
              enabled: root.coastEnabled
              onMoved: function(v) { root.coastDistance = v }
              onReleased: function(v) { root.setKey("distance", Math.round(v)) }
            }
          }

          Column {
            width: parent.width
            spacing: Style.space(4)
            opacity: root.coastEnabled ? 1 : 0.45

            Text {
              text: "Speed · " + Model.formatSpeed(speedSlider.dragging ? speedSlider.liveValue : root.coastSpeed)
              color: root.contentMuted
              font.family: root.contentFontFamily
              font.pixelSize: Style.font.caption
              font.bold: true
            }

            PanelSlider {
              id: speedSlider
              width: parent.width
              bar: root.bar
              minimum: 0.25
              maximum: 4.0
              step: 0.05
              value: root.coastSpeed
              enabled: root.coastEnabled
              onMoved: function(v) { root.coastSpeed = v }
              onReleased: function(v) { root.setKey("speed", v.toFixed(2)) }
            }
          }

          Dropdown {
            id: easingDropdown
            width: parent.width
            label: "Easing"
            value: root.coastEasing
            options: Model.easingOptions()
            foreground: root.contentForeground
            fontFamily: root.contentFontFamily
            enabled: root.coastEnabled
            onChanged: function(value) { root.setKey("easing", value) }
          }

          Button {
            width: parent.width
            text: "Restore defaults"
            foreground: root.contentForeground
            fontFamily: root.contentFontFamily
            enabled: !root.applying
            onClicked: root.runSettings(["restore"])
          }
        }
      }
    }
  }
}
