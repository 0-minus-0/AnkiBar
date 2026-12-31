import QtQuick
import qs.Commons
import qs.Commons as Commons

// One styled block of an Anki card (any note type): tinted rounded box with
// its own accent bar, optional uniform border, label chip, audio play
// button(s), rich text paragraphs and images. Colours, sizes and light/dark
// values all come from the note's own CSS via the generic bridge.
Rectangle {
  id: root

  property var section: ({})
  property color foreground: Commons.Color.foreground
  property color accent: Commons.Color.accent
  property string fontFamily: Style.font.family
  property real fontScale: 1.0
  property real maxImageWidth: 9999
  property real maxImageHeight: 9999
  property string playingUri: ""
  property bool darkTheme: false

  signal audioRequested(string uri)

  function cssNumber(value, fallback) {
    if (value === undefined || value === null || value === "") return fallback
    var n = Number(value)
    return isNaN(n) ? fallback : n
  }

  function _asList(value) {
    if (!value) return []
    if (Array.isArray(value)) return value
    var out = []
    for (var i = 0; i < value.length; i++) out.push(value[i])
    return out
  }

  readonly property var sec: root.section || ({})
  readonly property var blocks: _asList(sec.blocks)
  readonly property var audio: _asList(sec.audio)
  readonly property string labelText: sec.label ? String(sec.label) : ""
  readonly property real uiScale: Math.max(0.5, root.fontScale)

  // Accent comes from the note's CSS (light/dark); the plugin's own accent is
  // only a last-resort fallback when a note leaves it unset.
  readonly property color toneAccent: (root.darkTheme && sec.darkAccent)
      ? sec.darkAccent
      : (sec.accent ? sec.accent : root.accent)
  readonly property color sectionBg: (root.darkTheme && sec.darkBg) ? sec.darkBg
      : (sec.bg ? sec.bg : Qt.rgba(toneAccent.r, toneAccent.g, toneAccent.b, root.darkTheme ? 0.16 : 0.08))
  readonly property color labelInk: (root.darkTheme && sec.darkLabelInk) ? sec.darkLabelInk
      : (sec.labelInk ? sec.labelInk : root.toneAccent)
  readonly property color labelBg: (root.darkTheme && sec.darkLabelBg) ? sec.darkLabelBg
      : (sec.labelBg ? sec.labelBg : Qt.rgba(toneAccent.r, toneAccent.g, toneAccent.b, root.darkTheme ? 0.22 : 0.14))

  readonly property real cssBorderWidth: cssNumber(sec.borderWidth, 4)
  readonly property real barWidth: cssBorderWidth > 0 ? Math.max(3, Math.round(cssBorderWidth * Math.min(1.05, uiScale + 0.05))) : 0
  readonly property real cornerRadius: Math.max(0, Math.round(cssNumber(sec.radius, 8) * Math.min(1.0, uiScale + 0.1)))
  readonly property real padTop: Math.max(0, Math.round(cssNumber(sec.paddingTop, 12) * uiScale))
  readonly property real padRight: Math.max(0, Math.round(cssNumber(sec.paddingRight, 14) * uiScale))
  readonly property real padBottom: Math.max(0, Math.round(cssNumber(sec.paddingBottom, 14) * uiScale))
  readonly property real padLeft: Math.max(0, Math.round(cssNumber(sec.paddingLeft, 14) * uiScale))
  readonly property real innerSpacing: Math.max(4, Math.round(7 * uiScale))
  readonly property real boxBorderWidth: Math.max(0, Math.round(cssNumber(sec.boxBorderWidth, 0) * Math.min(1.05, uiScale + 0.05)))
  readonly property bool labelUppercase: sec.labelUppercase !== false

  readonly property real labelFontPx: Math.max(9, Math.round(cssNumber(sec.labelSize, 13) * uiScale))
  readonly property real labelPadX: Math.max(6, Math.round(8 * uiScale))
  readonly property real labelPadY: Math.max(2, Math.round(2.5 * uiScale))
  readonly property real labelHeight: Math.max(16, Math.round(labelFontPx * 1.65))
  readonly property real audioButtonSize: Math.max(18, Math.round(labelFontPx * 1.85))
  readonly property real labelRowHeight: Math.max(labelHeight, audioButtonSize)
  readonly property bool hasLabelRow: labelText !== "" || audio.length > 0

  width: parent ? parent.width : 0
  height: implicitHeight
  implicitHeight: content.implicitHeight + padTop + padBottom
  color: sectionBg
  radius: cornerRadius
  border.width: boxBorderWidth > 0 ? Math.max(1, boxBorderWidth) : 0
  border.color: (root.darkTheme && sec.boxBorderColorDark)
      ? sec.boxBorderColorDark
      : (sec.boxBorderColor ? sec.boxBorderColor : "transparent")
  clip: true

  Rectangle {
    visible: root.barWidth > 0
    width: root.barWidth
    anchors.left: parent.left
    anchors.top: parent.top
    anchors.bottom: parent.bottom
    color: root.toneAccent
  }

  Column {
    id: content
    anchors.left: parent.left
    anchors.right: parent.right
    anchors.top: parent.top
    anchors.leftMargin: root.barWidth + root.padLeft
    anchors.rightMargin: root.padRight
    anchors.topMargin: root.padTop
    spacing: root.innerSpacing

    Item {
      id: labelRow
      visible: root.hasLabelRow
      width: parent.width
      height: visible ? root.labelRowHeight : 0

      Row {
        anchors.verticalCenter: parent.verticalCenter
        spacing: Math.max(6, Math.round(8 * root.uiScale))

        Rectangle {
          visible: root.labelText !== ""
          anchors.verticalCenter: parent.verticalCenter
          width: labelText.implicitWidth + root.labelPadX * 2
          height: root.labelHeight
          radius: Math.max(2, Math.round(4 * root.uiScale))
          color: root.labelBg

          Text {
            id: labelText
            anchors.centerIn: parent
            textFormat: Text.PlainText
            text: root.labelUppercase ? root.labelText.toUpperCase() : root.labelText
            color: root.labelInk
            font.family: root.fontFamily
            font.pixelSize: root.labelFontPx
            font.weight: Number(root.sec.labelWeight) || 700
            font.letterSpacing: Number(root.sec.labelLetterSpacing || 0) * root.uiScale
          }
        }

        Repeater {
          model: root.audio
          delegate: Rectangle {
            id: playButton
            required property string modelData
            required property int index
            readonly property bool playing: root.playingUri === modelData

            width: root.audioButtonSize
            height: root.audioButtonSize
            radius: width / 2
            color: playing ? root.toneAccent : "transparent"
            border.width: Math.max(1, Math.round(2 * Math.min(1.0, root.uiScale + 0.2)))
            border.color: root.toneAccent
            anchors.verticalCenter: parent.verticalCenter

            Text {
              anchors.centerIn: parent
              textFormat: Text.PlainText
              text: playButton.playing ? "󰏤" : "󰕾"
              color: playButton.playing ? "#ffffff" : root.labelInk
              font.family: root.fontFamily
              font.pixelSize: Math.max(11, Math.round(root.labelFontPx * 1.15))
            }

            MouseArea {
              anchors.fill: parent
              hoverEnabled: true
              cursorShape: Qt.PointingHandCursor
              onClicked: root.audioRequested(playButton.modelData)
            }
          }
        }
      }
    }

    Repeater {
      model: root.blocks
      delegate: Item {
        id: blockItem
        required property var modelData
        required property int index
        width: content.width
        height: {
          if (!modelData) return 0
          if (modelData.type === "image") return imageFrame.visible ? imageFrame.height : 0
          return bodyText.implicitHeight
        }

        Text {
          id: bodyText
          visible: blockItem.modelData && blockItem.modelData.type === "text"
          width: parent.width
          textFormat: Text.RichText
          wrapMode: Text.Wrap
          text: {
            if (!blockItem.modelData || blockItem.modelData.type !== "text") return ""
            if (root.darkTheme && blockItem.modelData.htmlDark) return blockItem.modelData.htmlDark
            return blockItem.modelData.html || ""
          }
          color: {
            if (root.darkTheme && blockItem.modelData && blockItem.modelData.colorDark)
              return blockItem.modelData.colorDark
            if (root.darkTheme && blockItem.modelData && blockItem.modelData.adaptiveColor)
              return root.foreground
            return (blockItem.modelData && blockItem.modelData.color) ? blockItem.modelData.color : root.foreground
          }
          font.family: root.fontFamily
          font.pixelSize: Math.max(11, Math.round((Number(blockItem.modelData && blockItem.modelData.fontSize) || 18) * root.uiScale))
          font.weight: blockItem.modelData && blockItem.modelData.fontWeight ? blockItem.modelData.fontWeight : Font.Normal
          font.italic: !!(blockItem.modelData && blockItem.modelData.italic)
          font.letterSpacing: Number((blockItem.modelData && blockItem.modelData.letterSpacing) || 0) * root.uiScale
          font.capitalization: (blockItem.modelData && blockItem.modelData.uppercase) ? Font.AllUppercase : Font.MixedCase
          lineHeight: Number((blockItem.modelData && blockItem.modelData.lineHeight) || 1.35)
          lineHeightMode: Text.ProportionalHeight
          horizontalAlignment: (blockItem.modelData && blockItem.modelData.align === "center") ? Text.AlignHCenter : Text.AlignLeft
        }

        Rectangle {
          id: imageFrame
          visible: blockItem.modelData && blockItem.modelData.type === "image"
          readonly property real ratio: (innerImage.implicitWidth > 0 && innerImage.implicitHeight > 0)
              ? (innerImage.implicitWidth / innerImage.implicitHeight) : 1.0
          readonly property real maxW: Math.min(root.maxImageWidth, content.width)
          readonly property real fitW: Math.max(1, Math.min(maxW, root.maxImageHeight * ratio))
          anchors.horizontalCenter: parent.horizontalCenter
          width: fitW
          height: innerImage.status === Image.Error ? 0 : fitW / ratio
          radius: Math.max(0, Math.round((Number(blockItem.modelData && blockItem.modelData.radius) || 8) * Math.min(1.0, root.uiScale + 0.15)))
          color: (root.darkTheme && blockItem.modelData && blockItem.modelData.bgDark)
              ? blockItem.modelData.bgDark
              : ((blockItem.modelData && blockItem.modelData.bg) ? blockItem.modelData.bg : "transparent")
          border.width: Number((blockItem.modelData && blockItem.modelData.borderWidth) || 0) > 0 ? Math.max(1, Math.round(Number(blockItem.modelData.borderWidth))) : 0
          border.color: (root.darkTheme && blockItem.modelData && blockItem.modelData.borderColorDark)
              ? blockItem.modelData.borderColorDark
              : ((blockItem.modelData && blockItem.modelData.borderColor) ? blockItem.modelData.borderColor : Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.15))
          clip: true

          Image {
            id: innerImage
            anchors.fill: parent
            anchors.margins: imageFrame.border.width
            source: (blockItem.modelData && blockItem.modelData.type === "image") ? (blockItem.modelData.src || "") : ""
            sourceSize.width: 1200
            sourceSize.height: 1200
            asynchronous: true
            cache: true
            smooth: true
            fillMode: Image.PreserveAspectFit
            verticalAlignment: Image.AlignVCenter
            horizontalAlignment: Image.AlignHCenter
          }
        }
      }
    }
  }
}
