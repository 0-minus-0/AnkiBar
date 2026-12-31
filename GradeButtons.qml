import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// The four Anki grades. Each button sits above the interval label Anki itself
// reported for that answer (`nextReviews`), plus the keyboard shortcut.
Row {
  id: root

  property var labels: []
  property color foreground: Commons.Color.foreground
  property color urgent: Commons.Color.urgent
  property string fontFamily: Style.font.family
  property real fontSize: Style.font.bodySmall
  property real captionSize: Style.font.caption
  property bool enabled: true
  property real verticalPadding: Style.spacing.controlPaddingY
  property real buttonRadius: Style.cornerRadius

  signal graded(int ease)

  spacing: Style.spacing.sm
  readonly property real cellWidth: (width - spacing * 3) / 4

  Repeater {
    model: [
      { ease: 1, label: "Again", key: "1", tone: "urgent" },
      { ease: 2, label: "Hard", key: "2", tone: "muted" },
      { ease: 3, label: "Good", key: "3", tone: "accent" },
      { ease: 4, label: "Easy", key: "4", tone: "muted" }
    ]

    delegate: Column {
      id: cell
      required property var modelData
      width: root.cellWidth
      spacing: Style.spacing.xxs

      Button {
        width: parent.width
        text: cell.modelData.label
        bordered: true
        verticalPadding: root.verticalPadding
        foreground: cell.modelData.tone === "urgent" ? root.urgent
                  : cell.modelData.tone === "accent" ? Commons.Color.accent
                  : root.foreground
        accent: cell.modelData.tone === "urgent" ? root.urgent : Commons.Color.accent
        fontFamily: root.fontFamily
        fontSize: root.fontSize
        opacity: root.enabled ? 1.0 : 0.5
        onClicked: if (root.enabled) root.graded(cell.modelData.ease)
      }

      Text {
        textFormat: Text.PlainText
        width: parent.width
        horizontalAlignment: Text.AlignHCenter
        elide: Text.ElideRight
        text: {
          var when = (root.labels && root.labels.length > cell.modelData.ease - 1)
              ? String(root.labels[cell.modelData.ease - 1] || "") : ""
          return when !== "" ? (when + "  ·  " + cell.modelData.key) : cell.modelData.key
        }
        color: root.foreground
        opacity: 0.45
        font.family: root.fontFamily
        font.pixelSize: root.captionSize
      }
    }
  }
}
