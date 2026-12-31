import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// In-plugin settings form. Omarchy stores bar-widget settings in shell.json
// but does not draw a form for a plugin's manifest schema, so this is the
// visible place to enter the AnkiConnect endpoint/API key and test it (with
// setup help for a fresh Anki install).
Item {
  id: root

  property var session: null
  property color foreground: Commons.Color.foreground
  property color accent: Commons.Color.accent
  property color urgent: Commons.Color.urgent
  property string fontFamily: Style.font.family
  property bool compact: false

  property string resultText: ""
  property bool resultOk: false
  property bool resultUrgent: false
  property bool testing: false
  property bool saving: false

  readonly property bool editing: endpointField.activeFocus || apiKeyField.activeFocus || deckField.activeFocus
  readonly property real uiScale: root.compact ? 0.92 : 1.0

  signal saveRequested(var values)
  signal cancelRequested()

  width: parent ? parent.width : 0
  implicitHeight: column.implicitHeight

  Keys.onPressed: function(event) {
    if (event.key === Qt.Key_Escape) {
      root.cancelRequested()
      event.accepted = true
    }
  }

  function load() {
    var s = root.session || null
    var cfg = (s && s.config) ? s.config : ({})
    endpointField.text = String(cfg.endpoint || (s && s.endpoint) || "http://127.0.0.1:8765")
    apiKeyField.text = String(cfg.apiKey || "")
    deckField.text = String(cfg.defaultDeck || "")
    var st = (s && s.settings) ? s.settings : ({})
    autoSyncRow.checked = st.autoSync !== false
    syncOnCloseRow.checked = st.syncOnClose !== false
    showCountRow.checked = st.showCount !== false
    root.resultText = ""
    root.resultOk = false
    root.resultUrgent = false
    root.testing = false
    root.saving = false
  }

  function focusFirst() {
    endpointField.forceActiveFocus()
    endpointField.selectAll()
  }

  function values() {
    return {
      endpoint: String(endpointField.text || "").trim(),
      apiKey: String(apiKeyField.text || "").trim(),
      deck: String(deckField.text || "").trim(),
      autoSync: !!autoSyncRow.checked,
      syncOnClose: !!syncOnCloseRow.checked,
      showCount: !!showCountRow.checked
    }
  }

  function setError(message) {
    root.testing = false
    root.saving = false
    root.resultText = String(message || "Something went wrong")
    root.resultOk = false
    root.resultUrgent = true
  }

  function testConnection() {
    if (root.testing || root.saving) return
    if (!root.session) {
      root.setError("Anki bridge is not running")
      return
    }
    var ep = String(endpointField.text || "").trim()
    var key = String(apiKeyField.text || "").trim()
    root.testing = true
    root.resultText = "Testing connection…"
    root.resultOk = false
    root.resultUrgent = false
    root.session.testConnection(ep, key, function(err, r) {
      root.testing = false
      if (err || !r || !r.ok) {
        root.resultText = "Connection failed: " + String(err || "no response")
        root.resultOk = false
        root.resultUrgent = true
        return
      }
      root.resultText = "Connected — AnkiConnect " + String(r.version || "?")
          + " · " + Number(r.decks || 0) + " decks"
      root.resultOk = true
      root.resultUrgent = false
    })
  }

  component FieldLabel: Text {
    textFormat: Text.PlainText
    color: root.foreground
    opacity: 0.65
    font.family: root.fontFamily
    font.pixelSize: Math.max(10, Math.round(Style.font.caption * root.uiScale))
    font.bold: true
    font.letterSpacing: 0.4
  }

  component SwitchRow: Item {
    id: row
    property string label: ""
    property bool checked: false
    signal toggled()

    width: parent ? parent.width : 0
    height: Math.max(26, Math.round(Style.font.bodySmall * 1.7))

    MouseArea {
      anchors.fill: parent
      hoverEnabled: true
      cursorShape: Qt.PointingHandCursor
      onClicked: row.toggled()
    }

    Text {
      anchors.left: parent.left
      anchors.right: toggle.left
      anchors.rightMargin: Style.space(8)
      anchors.verticalCenter: parent.verticalCenter
      textFormat: Text.PlainText
      elide: Text.ElideRight
      text: row.label
      color: root.foreground
      font.family: root.fontFamily
      font.pixelSize: Math.max(11, Math.round(Style.font.bodySmall * root.uiScale))
    }

    ToggleSwitch {
      id: toggle
      anchors.right: parent.right
      anchors.verticalCenter: parent.verticalCenter
      checked: row.checked
      interactive: false
      cursorRing: false
      trackHeight: 18
      trackWidth: 34
      foreground: root.foreground
      accent: root.accent
    }
  }

  Column {
    id: column
    width: parent.width
    spacing: Style.space(8)

    Text {
      width: parent.width
      wrapMode: Text.Wrap
      textFormat: Text.PlainText
      text: "Connect this plugin to the Anki collection on your computer or server."
      color: root.foreground
      opacity: 0.65
      font.family: root.fontFamily
      font.pixelSize: Math.max(11, Math.round(Style.font.bodySmall * root.uiScale))
      lineHeight: 1.18
    }

    Column {
      width: parent.width
      spacing: Style.space(3)
      FieldLabel { text: "ANKICONNECT URL" }
      TextField {
        id: endpointField
        width: parent.width
        foreground: root.foreground
        accent: root.accent
        placeholderText: "http://127.0.0.1:8765"
        font.pixelSize: Math.max(12, Math.round(Style.font.body * root.uiScale))
        selectByMouse: true
        activeFocusOnTab: true
        Keys.onEscapePressed: function(event) { root.cancelRequested(); event.accepted = true }
        Keys.onReturnPressed: function(event) { root.testConnection(); event.accepted = true }
      }
    }

    Column {
      width: parent.width
      spacing: Style.space(3)
      FieldLabel { text: "API KEY (OPTIONAL)" }
      TextField {
        id: apiKeyField
        width: parent.width
        foreground: root.foreground
        accent: root.accent
        password: true
        placeholderText: "Only if AnkiConnect has an apiKey"
        font.pixelSize: Math.max(12, Math.round(Style.font.body * root.uiScale))
        selectByMouse: true
        activeFocusOnTab: true
        Keys.onEscapePressed: function(event) { root.cancelRequested(); event.accepted = true }
      }
    }

    Column {
      width: parent.width
      spacing: Style.space(3)
      FieldLabel { text: "DEFAULT DECK (OPTIONAL)" }
      TextField {
        id: deckField
        width: parent.width
        foreground: root.foreground
        accent: root.accent
        placeholderText: "Blank picks the busiest deck · __all__ = all decks"
        font.pixelSize: Math.max(12, Math.round(Style.font.body * root.uiScale))
        selectByMouse: true
        activeFocusOnTab: true
        Keys.onEscapePressed: function(event) { root.cancelRequested(); event.accepted = true }
      }
    }

    Row {
      width: parent.width
      spacing: Style.space(8)

      Button {
        width: (parent.width - parent.spacing) / 2
        text: root.testing ? "Testing…" : "Test connection"
        bordered: true
        focusable: true
        foreground: root.foreground
        accent: root.accent
        fontFamily: root.fontFamily
        fontSize: Math.max(11, Math.round(Style.font.bodySmall * root.uiScale))
        enabled: !root.testing && !root.saving
        opacity: enabled ? 1.0 : 0.5
        onClicked: root.testConnection()
      }

      Button {
        width: (parent.width - parent.spacing) / 2
        text: root.saving ? "Saving…" : "Save"
        bordered: true
        focusable: true
        foreground: Commons.Color.accent
        accent: Commons.Color.accent
        fontFamily: root.fontFamily
        fontSize: Math.max(11, Math.round(Style.font.bodySmall * root.uiScale))
        enabled: !root.testing && !root.saving
        opacity: enabled ? 1.0 : 0.5
        onClicked: {
          if (root.testing || root.saving) return
          root.saveRequested(root.values())
        }
      }
    }

    Text {
      width: parent.width
      visible: root.resultText !== ""
      wrapMode: Text.Wrap
      textFormat: Text.PlainText
      text: root.resultText
      color: root.resultUrgent ? root.urgent : (root.resultOk ? Commons.Color.accent : root.foreground)
      opacity: root.resultText === "Testing connection…" ? 0.6 : 0.95
      font.family: root.fontFamily
      font.pixelSize: Math.max(10, Math.round(Style.font.bodySmall * root.uiScale))
      lineHeight: 1.18
    }

    SwitchRow {
      id: autoSyncRow
      label: "Sync with AnkiWeb automatically"
      onToggled: checked = !checked
    }
    SwitchRow {
      id: syncOnCloseRow
      label: "Sync when closing a surface"
      onToggled: checked = !checked
    }
    SwitchRow {
      id: showCountRow
      label: "Show due count in the bar"
      onToggled: checked = !checked
    }

    Rectangle {
      width: parent.width
      height: helpColumn.implicitHeight + Style.space(14)
      radius: Style.cornerRadius
      color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.04)

      Column {
        id: helpColumn
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: Style.space(8)
        spacing: Style.space(3)

        Text {
          textFormat: Text.PlainText
          text: "NEW TO ANKI?"
          color: root.foreground
          opacity: 0.7
          font.family: root.fontFamily
          font.pixelSize: Math.max(9, Math.round(Style.font.caption * 0.92))
          font.bold: true
          font.letterSpacing: 0.5
        }

        Text {
          width: parent.width
          wrapMode: Text.Wrap
          textFormat: Text.PlainText
          text: "1. Open Anki → Tools → Add-ons → Get Add-ons.\n"
              + "2. Enter code 2055492159, install AnkiConnect, restart Anki.\n"
              + "3. Local URL: http://127.0.0.1:8765. For a remote Anki, AnkiConnect must listen on 0.0.0.0 and the port must be reachable.\n"
              + "4. Press Test connection, then Save."
          color: root.foreground
          opacity: 0.6
          font.family: root.fontFamily
          font.pixelSize: Math.max(10, Math.round(Style.font.caption * 0.95))
          lineHeight: 1.22
        }
      }
    }
  }
}
