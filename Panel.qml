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
  property bool coastTapToClick: true
  property string coastError: ""
  property bool applying: false
  property bool installStarted: false
  readonly property string coastVersion: "0.1.3"
  readonly property int maxProcessOutput: 8192
  readonly property int helperDeadlineMs: 10000
  readonly property string timeoutBin: "/usr/bin/timeout"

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
    if (text && text.length > root.maxProcessOutput) {
      root.coastError = "Helper output was too large"
      return
    }
    var parsed = Model.parseStatus(text)
    root.coastLoaded = parsed.loaded === true
    root.coastMapped = parsed.mapped === true
    root.coastEnabled = parsed.enabled === true
    root.coastSpeed = Number(parsed.speed)
    root.coastDistance = Number(parsed.distance)
    root.coastSmoothness = Number(parsed.smoothness)
    root.coastEasing = String(parsed.easing || "inertia")
    root.coastTouchpad = parsed.touchpad === true
    root.coastTapToClick = parsed.tap_to_click !== false
    root.coastError = String(parsed.error || "")
    if (root.coastLoaded) root.installStarted = false
  }

  function helperCommand(args) {
    return [root.timeoutBin, "--kill-after=2s", "8s"].concat([root.settingsBin]).concat(args)
  }

  function runSettings(args) {
    settingsProc.command = root.helperCommand(args)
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
    command: root.helperCommand(["status"])
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        if (text && text.length > root.maxProcessOutput) {
          root.coastError = "Helper output was too large"
          return
        }
        root.applyStatus(text)
      }
    }
    onRunningChanged: {
      if (running) statusWatchdog.restart()
      else statusWatchdog.stop()
    }
    onExited: function(exitCode) {
      statusWatchdog.stop()
      if (exitCode === 124 || exitCode === 137)
        root.coastError = "Timed out"
    }
  }

  Process {
    id: settingsProc
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        root.applying = false
        if (text && text.length > root.maxProcessOutput) {
          root.coastError = "Helper output was too large"
          return
        }
        root.applyStatus(text)
      }
    }
    onRunningChanged: {
      if (running) settingsWatchdog.restart()
      else settingsWatchdog.stop()
    }
    onExited: function(exitCode) {
      settingsWatchdog.stop()
      root.applying = false
      if (exitCode === 124 || exitCode === 137)
        root.coastError = "Timed out"
    }
  }

  Timer {
    id: statusWatchdog
    interval: root.helperDeadlineMs
    repeat: false
    onTriggered: {
      if (statusProc.running) statusProc.running = false
      root.coastError = "Timed out"
    }
  }

  Timer {
    id: settingsWatchdog
    interval: root.helperDeadlineMs
    repeat: false
    onTriggered: {
      if (settingsProc.running) settingsProc.running = false
      root.applying = false
      root.coastError = "Timed out"
    }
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
    contentHeight: panel.fittedContentHeight(Math.max(content.implicitHeight, Style.space(160)))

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

        Item {
          width: parent.width
          height: titleLabel.height

          Text {
            id: titleLabel
            text: "Coast"
            textFormat: Text.PlainText
            color: root.contentForeground
            font.family: root.contentFontFamily
            font.pixelSize: Style.font.subtitle
            font.bold: true
          }

          Text {
            text: root.coastVersion
            textFormat: Text.PlainText
            color: Color.muted
            font.family: root.contentFontFamily
            font.pixelSize: Style.font.caption
            x: titleLabel.width + Style.space(8)
            anchors.baseline: titleLabel.baseline
          }
        }

        Column {
          width: parent.width
          spacing: Style.space(10)
          visible: !root.coastLoaded

          Button {
            width: parent.width
            text: root.installStarted ? "Install again" : "Install"
            foreground: root.contentForeground
            fontFamily: root.contentFontFamily
            bordered: true
            enabled: !root.applying
            onClicked: root.startInstall()
          }

          Text {
            width: parent.width
            text: "Builds a small Hyprland plugin for this machine and starts it with your session. Visible terminal, no network, no sudo."
            textFormat: Text.PlainText
            color: root.contentMuted
            font.family: root.contentFontFamily
            font.pixelSize: Style.font.caption
            wrapMode: Text.WordWrap
          }

          Text {
            width: parent.width
            visible: root.coastMapped && !root.coastLoaded
            text: "A previous Coast plugin is still in Hyprland. Install replaces it."
            textFormat: Text.PlainText
            color: root.contentMuted
            font.family: root.contentFontFamily
            font.pixelSize: Style.font.caption
            wrapMode: Text.WordWrap
          }

          Text {
            width: parent.width
            visible: root.installStarted && root.coastError.length === 0
            text: "Building in a terminal. This panel updates when Coast is loaded."
            textFormat: Text.PlainText
            color: root.contentMuted
            font.family: root.contentFontFamily
            font.pixelSize: Style.font.caption
            wrapMode: Text.WordWrap
          }

          Text {
            width: parent.width
            visible: root.coastError.length > 0
            text: root.coastError
            textFormat: Text.PlainText
            color: root.contentMuted
            font.family: root.contentFontFamily
            font.pixelSize: Style.font.caption
            wrapMode: Text.WordWrap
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

          Toggle {
            width: parent.width
            label: "Tap to click"
            description: "Tapping the trackpad sends a click"
            checked: root.coastTapToClick
            foreground: root.contentForeground
            onClicked: root.setKey("tap_to_click", !root.coastTapToClick)
          }

          Column {
            width: parent.width
            spacing: Style.space(4)
            opacity: root.coastEnabled ? 1 : 0.45

            Text {
              text: "Smoothness · " + Model.formatSmoothness(smoothnessSlider.dragging ? smoothnessSlider.liveValue : root.coastSmoothness)
              textFormat: Text.PlainText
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
              textFormat: Text.PlainText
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
              textFormat: Text.PlainText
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
            bordered: true
            enabled: !root.applying
            onClicked: root.runSettings(["restore"])
          }
        }
      }
    }
  }
}
