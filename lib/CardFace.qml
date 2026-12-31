import QtQuick
import qs.Commons
import qs.Commons as Commons

// Renders one card face from the bridge's block list. Styled notes (KOReader,
// Canadian Citizenship, custom note types, ...) arrive as coloured boxes
// (CardSection) with label chips and audio play buttons; plain notes arrive
// as flat text/image blocks. Inline HTML is built only from the backend's
// whitelist, and every block comes from the bridge (raw card text never
// reaches Qt's AutoText parser).
Column {
  id: root

  property var blocks: []
  property color foreground: Commons.Color.foreground
  property color accent: Commons.Color.accent
  property string fontFamily: Style.font.family
  property real fontSize: Style.font.body
  property real labelSize: Math.max(10, Math.round(root.fontSize * 0.72))
  property real fontScale: 1.0
  property real maxImageWidth: 9999
  property real maxImageHeight: 9999
  property real blockSpacing: Style.space(8)
  property string playingUri: ""
  property bool darkTheme: false

  signal audioRequested(string uri)

  spacing: root.blockSpacing

  Repeater {
    model: Array.isArray(root.blocks) ? root.blocks : []

    delegate: Item {
      id: block
      required property var modelData
      required property int index
      readonly property bool isSection: !!modelData && modelData.type === "section"
      readonly property bool isImage: !!modelData && modelData.type === "image"
      readonly property bool isText: !!modelData && modelData.type === "text"

      width: root.width
      height: {
        if (!modelData) return 0
        if (isSection) return sectionItem.implicitHeight
        if (isImage) return img.status === Image.Error ? 0 : img.height
        return text.implicitHeight
      }

      CardSection {
        id: sectionItem
        visible: block.isSection
        width: parent.width
        section: block.modelData || ({})
        foreground: root.foreground
        accent: root.accent
        fontFamily: root.fontFamily
        fontScale: root.fontScale
        maxImageWidth: root.maxImageWidth
        maxImageHeight: root.maxImageHeight
        playingUri: root.playingUri
        darkTheme: root.darkTheme
        onAudioRequested: function(uri) { root.audioRequested(uri) }
      }

      Text {
        id: text
        visible: block.isText
        width: parent.width
        textFormat: Text.RichText
        wrapMode: Text.Wrap
        text: {
          if (!block.isText) return ""
          if (root.darkTheme && block.modelData.htmlDark) return block.modelData.htmlDark
          return block.modelData.html || ""
        }
        color: {
          if (!block.isText) return root.foreground
          if (root.darkTheme && block.modelData.colorDark) return block.modelData.colorDark
          if (block.modelData.role === "label") return root.accent
          if (root.darkTheme && block.modelData.adaptiveColor) return root.foreground
          return block.modelData.color ? block.modelData.color : root.foreground
        }
        opacity: (block.isText && block.modelData.role === "label") ? 0.95 : 1.0
        font.family: root.fontFamily
        font.pixelSize: {
          if (!block.isText) return root.fontSize
          if (block.modelData.fontSize) return Math.max(9, Math.round(Number(block.modelData.fontSize) * root.fontScale))
          return block.modelData.role === "label" ? root.labelSize : root.fontSize
        }
        font.weight: {
          if (!block.isText) return Font.Normal
          if (block.modelData.fontWeight) return block.modelData.fontWeight
          return (block.modelData.role === "label" || block.modelData.role === "heading") ? Font.Bold : Font.Normal
        }
        font.italic: !!(block.isText && block.modelData.italic)
        font.capitalization: (block.isText && (block.modelData.uppercase || block.modelData.role === "label"))
            ? Font.AllUppercase : Font.MixedCase
        font.letterSpacing: {
          if (!block.isText) return 0
          if (block.modelData.letterSpacing) return Number(block.modelData.letterSpacing) * root.fontScale
          return block.modelData.role === "label" ? 0.6 : 0
        }
        lineHeight: (block.isText && block.modelData.lineHeight) ? Number(block.modelData.lineHeight) : 1.16
        lineHeightMode: Text.ProportionalHeight
        horizontalAlignment: (block.isText && block.modelData.align === "center") ? Text.AlignHCenter
            : ((block.isText && block.modelData.align === "right") ? Text.AlignRight : Text.AlignLeft)
      }

      Image {
        id: img
        visible: block.isImage && status !== Image.Error
        anchors.horizontalCenter: parent.horizontalCenter
        source: block.isImage ? (block.modelData.src || "") : ""
        sourceSize.width: 900
        sourceSize.height: 900
        asynchronous: true
        cache: true
        smooth: true
        fillMode: Image.PreserveAspectFit
        readonly property real ratio: (implicitWidth > 0 && implicitHeight > 0) ? (implicitWidth / implicitHeight) : 1.0
        readonly property real fittedWidth: Math.max(1, Math.min(Math.min(root.maxImageWidth, root.width), root.maxImageHeight * ratio))
        width: fittedWidth
        height: fittedWidth / ratio
      }
    }
  }
}
