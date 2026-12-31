import QtQuick
import qs.Commons
import qs.Commons as Commons

// Scrollable deck chooser shared by the panel and the overlay. Presentational:
// the host owns the highlighted index and handles the keyboard; hovering a row
// moves the highlight and clicking a row switches to it.
Item {
  id: root

  property var decks: []
  property string currentDeck: ""
  property int selectedIndex: 0
  property color foreground: Commons.Color.foreground
  property color accent: Commons.Color.accent
  property string fontFamily: Style.font.family
  property bool compact: false
  property real rowHeight: root.compact ? Style.space(34) : Style.space(42)
  property real maxListHeight: Style.space(360)

  signal hovered(int index)
  signal chosen(string name)

  readonly property int count: Array.isArray(root.decks) ? root.decks.length : 0
  readonly property real rowSpacing: Style.space(4)
  implicitHeight: Math.min(root.maxListHeight,
      Math.max(root.rowHeight, root.count * root.rowHeight + Math.max(0, root.count - 1) * root.rowSpacing))
  clip: true

  function ensureVisible(index) {
    if (root.count <= 0) return
    var at = Math.max(0, Math.min(root.count - 1, index))
    list.positionViewAtIndex(at, ListView.Contain)
  }

  onSelectedIndexChanged: ensureVisible(selectedIndex)
  onVisibleChanged: if (visible) ensureVisible(selectedIndex)

  ListView {
    id: list
    anchors.fill: parent
    model: root.decks
    spacing: root.rowSpacing
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    interactive: contentHeight > height

    delegate: Rectangle {
      id: rowItem
      required property var modelData
      required property int index
      width: list.width
      height: root.rowHeight
      radius: Style.cornerRadius
      color: index === root.selectedIndex
          ? Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.12)
          : (rowMouse.containsMouse ? Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.05) : "transparent")
      border.width: index === root.selectedIndex ? Math.max(1, Style.space(1)) : 0
      border.color: Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.55)

      Rectangle {
        visible: rowItem.modelData && rowItem.modelData.name === root.currentDeck
        width: Math.max(4, Style.space(5))
        height: width
        radius: width / 2
        color: root.accent
        anchors.left: parent.left
        anchors.leftMargin: Style.space(4)
        anchors.verticalCenter: parent.verticalCenter
      }

      Text {
        anchors.left: parent.left
        anchors.leftMargin: Style.space(14)
        anchors.right: countsText.left
        anchors.rightMargin: Style.space(10)
        anchors.verticalCenter: parent.verticalCenter
        textFormat: Text.PlainText
        elide: Text.ElideRight
        text: rowItem.modelData ? (rowItem.modelData.label || rowItem.modelData.name || "") : ""
        color: root.foreground
        font.family: root.fontFamily
        font.pixelSize: root.compact ? Style.font.body : Style.font.subtitle
        font.bold: rowItem.index === root.selectedIndex
      }

      Text {
        id: countsText
        anchors.right: parent.right
        anchors.rightMargin: Style.space(12)
        anchors.verticalCenter: parent.verticalCenter
        textFormat: Text.PlainText
        text: {
          var d = rowItem.modelData || {}
          return Number(d.pending || 0) + " due  ·  " + Number(d.total || 0)
        }
        color: Number((rowItem.modelData || {}).pending || 0) > 0 ? root.accent : root.foreground
        opacity: Number((rowItem.modelData || {}).pending || 0) > 0 ? 1.0 : 0.55
        font.family: root.fontFamily
        font.pixelSize: root.compact ? Style.font.caption : Style.font.bodySmall
      }

      MouseArea {
        id: rowMouse
        anchors.fill: parent
        hoverEnabled: true
        onClicked: if (rowItem.modelData) root.chosen(rowItem.modelData.name)
        onEntered: root.hovered(rowItem.index)
      }
    }
  }
}
