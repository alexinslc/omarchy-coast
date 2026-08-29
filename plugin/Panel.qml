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
  property bool coastEnabled: true
  property real coastSpeed: 1.0
  property real coastDistance: 22.0
  property real coastSmoothness: 0.80
  property string coastEasing: "inertia"
  property bool applying: false

  readonly property string settingsBin: {
    var url = Qt.resolvedUrl("bin/coast-settings")
    return String(url).replace(/^file:\/\//, "")
  }

  readonly property color contentForeground: bar ? bar.foreground : Color.foreground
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
    root.coastEnabled = parsed.enabled === true
    root.coastSpeed = Number(parsed.speed)
    root.coastDistance = Number(parsed.distance)
    root.coastSmoothness = Number(parsed.smoothness)
    root.coastEasing = String(parsed.easing || "inertia")
  }

  function runSettings(args) {
    settingsProc.command = [root.settingsBin].concat(args)
    settingsProc.running = true
  }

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

        Text {
          width: parent.width
          text: root.coastLoaded ? "Mouse-wheel smoothing is loaded." : "Hyprland plugin is not loaded."
          color: Qt.darker(root.contentForeground, 1.4)
          font.family: root.contentFontFamily
          font.pixelSize: Style.font.caption
          wrapMode: Text.WordWrap
        }

        Toggle {
          width: parent.width
          label: "Enabled"
          description: "Smooth discrete wheel ticks"
          checked: root.coastEnabled
          foreground: root.contentForeground
          enabled: root.coastLoaded
          onClicked: root.setKey("enabled", !root.coastEnabled)
        }

        Column {
          width: parent.width
          spacing: Style.space(4)
          opacity: root.coastLoaded && root.coastEnabled ? 1 : 0.45

          Text {
            text: "Smoothness · " + Model.formatSmoothness(smoothnessSlider.dragging ? smoothnessSlider.liveValue : root.coastSmoothness)
            color: Qt.darker(root.contentForeground, 1.4)
            font.family: root.contentFontFamily
            font.pixelSize: Style.font.caption
            font.bold: true
          }

          PanelSlider {
            id: smoothnessSlider
            width: parent.width
            bar: root.bar
            minimum: 0.20
            maximum: 2.50
            step: 0.05
            value: root.coastSmoothness
            enabled: root.coastLoaded && root.coastEnabled
            onMoved: function(v) { root.coastSmoothness = v }
            onReleased: function(v) { root.setKey("smoothness", v.toFixed(2)) }
          }
        }

        Column {
          width: parent.width
          spacing: Style.space(4)
          opacity: root.coastLoaded && root.coastEnabled ? 1 : 0.45

          Text {
            text: "Distance · " + Model.formatDistance(distanceSlider.dragging ? distanceSlider.liveValue : root.coastDistance)
            color: Qt.darker(root.contentForeground, 1.4)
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
            enabled: root.coastLoaded && root.coastEnabled
            onMoved: function(v) { root.coastDistance = v }
            onReleased: function(v) { root.setKey("distance", Math.round(v)) }
          }
        }

        Column {
          width: parent.width
          spacing: Style.space(4)
          opacity: root.coastLoaded && root.coastEnabled ? 1 : 0.45

          Text {
            text: "Speed · " + Model.formatSpeed(speedSlider.dragging ? speedSlider.liveValue : root.coastSpeed)
            color: Qt.darker(root.contentForeground, 1.4)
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
            enabled: root.coastLoaded && root.coastEnabled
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
          enabled: root.coastLoaded && root.coastEnabled
          onChanged: function(value) { root.setKey("easing", value) }
        }

        Button {
          width: parent.width
          text: root.coastLoaded ? "Restore defaults" : "Load Coast"
          enabled: !root.applying
          onClicked: root.runSettings(root.coastLoaded ? ["restore"] : ["load"])
        }
      }
    }
  }
}
