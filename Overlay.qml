import QtQuick
import Quickshell
import Quickshell.Wayland
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "lib"
import "lib/Format.js" as Format

// Fullscreen review overlay, summoned by the shell (`omarchy-shell shell toggle
// 0m0.ankibar`). Same session and keys as the bar panel, on a
// larger surface with room for a bigger card face.
Item {
  id: root

  property var shell: null
  property var manifest: null
  property bool opened: false

  readonly property string pluginId: (root.manifest && root.manifest.id) || "0m0.ankibar"
  readonly property string pluginDir: decodeURIComponent(String(Qt.resolvedUrl(".")).replace(/^file:\/\//, "")).replace(/\/$/, "")

  property string fontFamily: Style.font.menuFamily
  property color background: Commons.Color.menu.background
  property color foreground: Commons.Color.menu.text
  property color borderColor: Commons.Color.menu.border
  property color scrim: Commons.Color.menu.scrim
  property color urgentColor: Commons.Color.urgent
  readonly property bool darkTheme: {
    var c = Commons.Color.menu.background
    if (!c) return false
    return (0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b) < 0.5
  }
  property var borderSpec: Border.surfaceSpec("menu", "border", root.borderColor, Math.max(1, Style.space(2)))
  readonly property int cornerRadius: Style.cornerRadius
  property int contentMargin: Style.spacing.panelPadding

  property string mode: "review"       // "review" | "decks" | "settings"
  property int pickerIndex: 0
  property string notice: ""
  property bool noticeUrgent: false
  property double _now: Date.now()

  readonly property int cardWidth: Math.min(Style.space(780), Math.round(overlayWindow.width * 0.72))
  readonly property int faceMinHeight: Math.round(overlayWindow.height * 0.10)
  readonly property int faceMaxHeight: Math.round(overlayWindow.height * 0.54)
  readonly property int questionFontSize: Style.font.display
  readonly property int answerFontSize: Style.font.heading
  readonly property int faceFontSize: session.revealed ? root.answerFontSize : root.questionFontSize

  // -------------------------------------------------------- plugin contract
  function open(payloadJson) {
    root.opened = true
    root.mode = "review"
    root.pickerIndex = 0
    root.notice = ""
    root._now = Date.now()
    Qt.callLater(function() { keyCatcher.forceActiveFocus() })
    session.active = true
    session.openSession()
  }

  function close() {
    root.opened = false
    root.mode = "review"
    session.active = false
    session.closeSurface()
    audio.stop()
  }

  function dismiss() {
    root.close()
    if (root.shell && typeof root.shell.hide === "function")
      root.shell.hide(root.pluginId)
  }

  function toggle() {
    if (root.opened) root.dismiss()
    else root.open("{}")
  }

  // ------------------------------------------------------------- helpers
  function showNotice(text, isUrgent) {
    root.notice = String(text || "")
    root.noticeUrgent = !!isUrgent
    noticeTimer.restart()
  }

  function sectionLabel() {
    if (root.mode === "settings") return "SETTINGS"
    if (root.mode === "decks") return "DECKS"
    if (session.loading) return "LOADING"
    if (!session.connected) return "OFFLINE"
    if (session.error !== "") return "PROBLEM"
    if (!session.hasCard) return session.pending > 0 ? "READING…" : "ALL CAUGHT UP"
    var kind = session.current.kind === "new" ? "NEW"
             : session.current.kind === "learn" ? "LEARNING" : "REVIEW"
    return (session.revealed ? "ANSWER" : "QUESTION") + "  ·  " + kind
  }

  function syncLabel() {
    return Format.syncText(session.syncStatus, session.syncAt, root._now)
  }

  function footerText() {
    if (root.notice !== "") return root.notice
    if (root.mode === "settings") return "tab  move   ·   enter  test/save   ·   esc  back"
    if (root.mode === "decks") return "↑ ↓  choose   ·   enter  switch   ·   esc  back"
    if (session.loading) return "esc  close"
    if (!session.connected || session.error !== "")
      return "s  settings   ·   r  retry   ·   esc  close"
    if (!session.hasCard)
      return "d  decks   ·   y  sync   ·   r  refresh   ·   s  settings   ·   esc  close"
    var scrollHint = root.faceScrollable() ? ["↑ ↓  scroll"] : []
    if (session.revealed) {
      var top = ["1  again", "2  hard", "3  good", "4  easy", "space  good"]
      if (session.canUndo) top.push("u  undo")
      if (audio.hasAudio) top.push("p  replay")
      if (scrollHint.length) top.push(scrollHint[0])
      return top.join("  ·  ") + "\n" + "d  decks  ·  y  sync  ·  f  panel  ·  s  settings  ·  esc  close"
    }
    var hints = ["space  reveal"]
    if (audio.hasAudio) hints.push("p  replay")
    if (scrollHint.length) hints.push(scrollHint[0])
    hints.push("d  decks", "y  sync", "f  panel", "s  settings", "esc  close")
    return hints.join("  ·  ")
  }

  function openDecks() {
    if (!session.decks || session.decks.length === 0) return
    var idx = 0
    for (var i = 0; i < session.decks.length; i++) {
      if (session.decks[i].name === session.deck) { idx = i; break }
    }
    root.pickerIndex = idx
    root.mode = "decks"
  }

  function closeDecks() { root.mode = "review" }

  function openSettings() {
    root.mode = "settings"
    root.notice = ""
    settingsView.load()
    Qt.callLater(function() { settingsView.focusFirst() })
  }

  function closeSettings() {
    root.mode = "review"
    root.notice = ""
    Qt.callLater(function() { keyCatcher.forceActiveFocus() })
  }

  function saveSettings(values) {
    settingsView.saving = true
    settingsView.resultText = ""
    session.saveSettings(values, function(err, r) {
      if (err || !r) {
        settingsView.setError(err || "Could not save settings")
        return
      }
      settingsView.saving = false
      if (root.shell && typeof root.shell.updateEntryInline === "function")
        root.shell.updateEntryInline(root.pluginId, r.entry)
      root.mode = "review"
      session.refresh()
      root.showNotice("Settings saved", false)
      Qt.callLater(function() { keyCatcher.forceActiveFocus() })
    })
  }

  function switchToPanel() {
    session.prepareHandoff(function(err) {
      root.dismiss()
      Quickshell.execDetached(["omarchy-shell", "0m0.ankibar", "toggle"])
    })
  }

  function chooseDeck(name) {
    root.mode = "review"
    if (name && name !== session.deck) session.selectDeck(name)
  }

  function movePicker(delta) {
    var n = session.decks ? session.decks.length : 0
    if (n <= 0) return
    root.pickerIndex = ((root.pickerIndex + delta) % n + n) % n
  }

  function faceScrollable() {
    return root.mode === "review" && session.hasCard && faceScroll.contentHeight > faceScroll.height + 1
  }

  function faceScrollStep() {
    return Math.max(48, Math.round(faceScroll.height * 0.18))
  }

  function scrollFaceBy(dy) {
    if (!root.faceScrollable()) return
    var maxY = Math.max(0, faceScroll.contentHeight - faceScroll.height)
    faceScroll.contentY = Math.max(0, Math.min(maxY, faceScroll.contentY + dy))
  }

  function scrollFacePage(dir) {
    root.scrollFaceBy(dir * Math.max(48, Math.round(faceScroll.height * 0.85)))
  }

  function scrollFaceTop() {
    faceScroll.contentY = 0
  }

  function scrollFaceBottom() {
    faceScroll.contentY = Math.max(0, faceScroll.contentHeight - faceScroll.height)
  }

  function handleCardChanged() {
    faceScroll.contentY = 0
    if (!session.hasCard) {
      audio.stop()
      return
    }
    audio.questionList = session.current.questionAudio || []
    audio.answerList = session.current.answerAudio || []
    audio.revealed = session.revealed
    audio.hasCard = true
  }

  function activate() {
    if (root.mode === "settings") return
    if (session.loading) return
    if (!session.connected || session.error !== "") { session.openSession(); return }
    if (session.hasCard) session.activate()
  }

  function grade(ease) {
    if (!session.hasCard || !session.revealed) return
    session.answer(ease)
  }

  function handleKey(event) {
    var key = event.key
    var k = event.text ? event.text.toLowerCase() : ""

    if (root.mode === "settings") {
      if (key === Qt.Key_Escape || k === "s") { root.closeSettings(); event.accepted = true }
      return
    }

    if (root.mode === "decks") {
      if (key === Qt.Key_Escape || k === "d") { root.closeDecks(); event.accepted = true; return }
      if (key === Qt.Key_Up || k === "k") { root.movePicker(-1); event.accepted = true; return }
      if (key === Qt.Key_Down || k === "j") { root.movePicker(1); event.accepted = true; return }
      if (key === Qt.Key_PageUp) { root.movePicker(-5); event.accepted = true; return }
      if (key === Qt.Key_PageDown) { root.movePicker(5); event.accepted = true; return }
      if (key === Qt.Key_Return || key === Qt.Key_Enter || key === Qt.Key_Space) {
        var chosen = session.decks ? session.decks[root.pickerIndex] : null
        if (chosen) root.chooseDeck(chosen.name)
        event.accepted = true
        return
      }
      return
    }

    if (key === Qt.Key_Escape) { root.dismiss(); event.accepted = true; return }
    if (key === Qt.Key_Down) { root.scrollFaceBy(root.faceScrollStep()); event.accepted = true; return }
    if (key === Qt.Key_Up) { root.scrollFaceBy(-root.faceScrollStep()); event.accepted = true; return }
    if (key === Qt.Key_PageDown) { root.scrollFacePage(1); event.accepted = true; return }
    if (key === Qt.Key_PageUp) { root.scrollFacePage(-1); event.accepted = true; return }
    if (key === Qt.Key_Home) { root.scrollFaceTop(); event.accepted = true; return }
    if (key === Qt.Key_End) { root.scrollFaceBottom(); event.accepted = true; return }
    if (key === Qt.Key_Space || key === Qt.Key_Return || key === Qt.Key_Enter) {
      if (event.isAutoRepeat) { event.accepted = true; return }
      root.activate()
      event.accepted = true
      return
    }
    // Everything below is a single command character.
    if (k === "j") root.scrollFaceBy(root.faceScrollStep())
    else if (k === "k") root.scrollFaceBy(-root.faceScrollStep())
    else if (k === "1") root.grade(1)
    else if (k === "2") root.grade(2)
    else if (k === "3") root.grade(3)
    else if (k === "4") root.grade(4)
    else if (k === "u") { if (session.canUndo) session.undo() }
    else if (k === "d") root.openDecks()
    else if (k === "y") session.sync(true)
    else if (k === "r") { root.notice = ""; session.refresh() }
    else if (k === "p") audio.replay()
    else if (k === "f") root.switchToPanel()
    else if (k === "s") root.openSettings()
    else return
    event.accepted = true
  }

  // -------------------------------------------------------------- session
  AnkiSession {
    id: session
    pluginDir: root.pluginDir
    pollWhenClosed: false

    onFailed: function(message) { root.showNotice(message, true) }
    onCardChanged: root.handleCardChanged()
    onSyncFinished: function(ok, message) {
      if (!root.opened) return
      if (ok) root.showNotice("Synced with AnkiWeb", false)
      else root.showNotice("Sync failed: " + message, true)
    }
  }

  AnkiAudio {
    id: audio
  }

  Timer {
    id: noticeTimer
    interval: 6500
    repeat: false
    onTriggered: root.notice = ""
  }

  Timer {
    id: clockTimer
    interval: 15000
    repeat: true
    running: root.opened
    triggeredOnStart: true
    onTriggered: root._now = Date.now()
  }

  // --------------------------------------------------------------- window
  OverlayWindow {
    id: overlayWindow
    shown: root.opened
    WlrLayershell.namespace: "0m-ankibar"

    Rectangle {
      anchors.fill: parent
      color: root.scrim
    }

    MouseArea {
      anchors.fill: parent
      onClicked: root.dismiss()
    }

    BorderSurface {
      id: card
      width: root.cardWidth
      height: Math.min(overlayWindow.height * 0.9, column.implicitHeight + root.contentMargin * 2)
      anchors.centerIn: parent
      radius: root.cornerRadius
      color: root.background
      borderSpec: root.borderSpec
      padding: root.contentMargin

      // Swallow clicks on the card so they do not dismiss the overlay.
      MouseArea { anchors.fill: parent; onClicked: {} }

      Item {
        id: keyCatcher
        anchors.fill: parent
        focus: true

        Keys.priority: Keys.BeforeItem
        Keys.onPressed: function(event) { root.handleKey(event) }
      }

      Item {
        anchors.fill: parent
        anchors.topMargin: card.contentTopInset
        anchors.rightMargin: card.contentRightInset
        anchors.bottomMargin: card.contentBottomInset
        anchors.leftMargin: card.contentLeftInset

        Column {
          id: column
          width: parent.width
          spacing: Style.space(14)

          PanelHero {
            width: parent.width
            title: "AnkiBar"
            meta: Format.heroMeta(session)
            foreground: root.foreground
            fontFamily: root.fontFamily

            iconComponent: Component {
              Text {
                textFormat: Text.PlainText
                text: "󰘸"
                color: root.foreground
                font.family: root.fontFamily
                font.pixelSize: Style.font.displayLarge
              }
            }

            trailingControl: Component {
              Row {
                spacing: Style.spacing.lg

                Text {
                  textFormat: Text.PlainText
                  anchors.verticalCenter: parent.verticalCenter
                  text: "󰒓"
                  color: root.foreground
                  opacity: 0.55
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.heading
                  MouseArea {
                    anchors.fill: parent
                    anchors.margins: -6
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.mode === "settings" ? root.closeSettings() : root.openSettings()
                  }
                }

                Text {
                  textFormat: Text.PlainText
                  anchors.verticalCenter: parent.verticalCenter
                  visible: session.answered > 0
                  text: session.answered + " answered"
                  color: root.foreground
                  opacity: 0.5
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.body
                }

                Text {
                  textFormat: Text.PlainText
                  anchors.verticalCenter: parent.verticalCenter
                  text: String(session.pending)
                  color: session.pending > 0 ? Commons.Color.accent : root.foreground
                  opacity: session.pending > 0 ? 1.0 : 0.4
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.display
                  font.bold: true
                }
              }
            }
          }

          PanelSeparator {
            width: parent.width
            foreground: root.foreground
          }

          Item {
            width: parent.width
            height: Math.max(sectionHeader.implicitHeight, syncStatus.implicitHeight)

            PanelSectionHeader {
              id: sectionHeader
              anchors.left: parent.left
              anchors.verticalCenter: parent.verticalCenter
              textFormat: Text.PlainText
              text: root.sectionLabel()
              foreground: root.foreground
              fontFamily: root.fontFamily
            }

            Text {
              id: syncStatus
              anchors.right: parent.right
              anchors.verticalCenter: parent.verticalCenter
              textFormat: Text.PlainText
              visible: text !== ""
              text: root.syncLabel()
              color: session.syncStatus === "error" ? root.urgentColor : root.foreground
              opacity: session.syncStatus === "error" ? 0.9 : 0.45
              font.family: root.fontFamily
              font.pixelSize: Style.font.bodySmall
            }
          }

          // ---- loading ------------------------------------------------
          Text {
            visible: root.mode === "review" && session.loading
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            textFormat: Text.PlainText
            text: "Reading your Anki deck…"
            color: root.foreground
            opacity: 0.55
            font.family: root.fontFamily
            font.pixelSize: Style.font.heading
            topPadding: Style.space(26)
            bottomPadding: Style.space(26)
          }

          // ---- offline / error ----------------------------------------
          Column {
            visible: root.mode === "review" && !session.loading
                     && (!session.connected || session.error !== "")
            width: parent.width
            spacing: Style.space(8)
            topPadding: Style.space(18)
            bottomPadding: Style.space(18)

            Text {
              width: parent.width
              horizontalAlignment: Text.AlignHCenter
              textFormat: Text.PlainText
              text: "Cannot reach Anki"
              color: root.urgentColor
              font.family: root.fontFamily
              font.pixelSize: Style.font.title
              font.bold: true
            }
            Text {
              width: parent.width
              horizontalAlignment: Text.AlignHCenter
              wrapMode: Text.Wrap
              textFormat: Text.PlainText
              text: session.error || "AnkiConnect did not answer."
              color: root.foreground
              opacity: 0.7
              font.family: root.fontFamily
              font.pixelSize: Style.font.body
              lineHeight: 1.2
            }
          }

          // ---- nothing due --------------------------------------------
          Column {
            visible: root.mode === "review" && !session.loading && session.connected
                     && session.error === "" && !session.hasCard
            width: parent.width
            spacing: Style.space(6)
            topPadding: Style.space(24)
            bottomPadding: Style.space(24)

            Text {
              width: parent.width
              horizontalAlignment: Text.AlignHCenter
              textFormat: Text.PlainText
              text: "Nothing due"
              color: root.foreground
              font.family: root.fontFamily
              font.pixelSize: Style.font.heading
              font.bold: true
            }
            Text {
              width: parent.width
              horizontalAlignment: Text.AlignHCenter
              wrapMode: Text.Wrap
              textFormat: Text.PlainText
              text: "No cards are waiting in " + session.deckLabel + ".\nSwitch deck with d, or come back later."
              color: root.foreground
              opacity: 0.6
              font.family: root.fontFamily
              font.pixelSize: Style.font.body
              lineHeight: 1.2
            }
          }

          // ---- card face ----------------------------------------------
          Item {
            id: faceArea
            visible: root.mode === "review" && session.hasCard
            width: parent.width
            height: Math.min(Math.max(faceColumn.implicitHeight, Math.min(root.faceMinHeight, root.faceMaxHeight)), root.faceMaxHeight)
            clip: true

            Flickable {
              id: faceScroll
              anchors.fill: parent
              contentWidth: width
              contentHeight: faceColumn.implicitHeight
              boundsBehavior: Flickable.StopAtBounds
              flickableDirection: Flickable.VerticalFlick
              interactive: contentHeight > height
              clip: true

              CardFace {
                id: faceColumn
                width: faceScroll.width
                blocks: session.hasCard ? (session.revealed ? session.current.answer : session.current.question) : []
                foreground: root.foreground
                accent: Commons.Color.accent
                fontFamily: root.fontFamily
                fontSize: root.faceFontSize
                labelSize: Math.max(10, Math.round(root.faceFontSize * 0.58))
                fontScale: 1.0
                maxImageWidth: Math.max(Style.space(260), root.cardWidth - Style.space(90))
                maxImageHeight: Math.min(Style.space(380), Math.round(overlayWindow.height * 0.34))
                blockSpacing: Style.space(10)
                playingUri: audio.playingUri
                darkTheme: root.darkTheme
                onAudioRequested: function(uri) { audio.playUri(uri) }
              }
            }

            // Fade at the bottom edge while more of the face is below the fold.
            Rectangle {
              anchors.left: parent.left
              anchors.right: parent.right
              anchors.bottom: parent.bottom
              height: Style.space(26)
              visible: faceScroll.contentHeight > faceArea.height + 1
                       && faceScroll.contentY < faceScroll.contentHeight - faceArea.height - 1
              gradient: Gradient {
                GradientStop { position: 0.0; color: "transparent" }
                GradientStop { position: 1.0; color: root.background }
              }
            }

            // Slim scroll thumb, shown only when the card continues off-screen.
            Rectangle {
              readonly property real overflow: Math.max(1, faceScroll.contentHeight - faceArea.height)
              visible: faceScroll.contentHeight > faceArea.height + 1
              anchors.right: parent.right
              anchors.rightMargin: 1
              y: {
                if (!visible) return 0
                var travel = Math.max(0, faceArea.height - height)
                return Math.max(0, Math.min(travel, (faceScroll.contentY / overflow) * travel))
              }
              width: 4
              height: Math.max(28, Math.round(faceArea.height * faceArea.height / Math.max(1, faceScroll.contentHeight)))
              radius: 2
              color: root.foreground
              opacity: 0.35
            }
          }

          // ---- reveal / grade -----------------------------------------
          Button {
            visible: root.mode === "review" && session.hasCard && !session.revealed
            width: parent.width
            text: "Show answer  ·  space"
            bordered: true
            foreground: root.foreground
            accent: Commons.Color.accent
            fontFamily: root.fontFamily
            fontSize: Style.font.body
            onClicked: session.reveal()
          }

          GradeButtons {
            visible: root.mode === "review" && session.hasCard && session.revealed
            width: parent.width
            labels: session.hasCard ? (session.current.nextReviews || []) : []
            foreground: root.foreground
            urgent: root.urgentColor
            fontFamily: root.fontFamily
            fontSize: Style.font.body
            captionSize: Style.font.bodySmall
            verticalPadding: Math.round(Style.spacing.controlPaddingY * 1.3)
            enabled: !session.busy && !session.syncInFlight
            onGraded: function(ease) { root.grade(ease) }
          }

          // ---- deck picker --------------------------------------------
          DeckPicker {
            visible: root.mode === "decks"
            width: parent.width
            decks: session.decks
            currentDeck: session.deck
            selectedIndex: root.pickerIndex
            foreground: root.foreground
            accent: Commons.Color.accent
            fontFamily: root.fontFamily
            compact: false
            maxListHeight: Math.round(overlayWindow.height * 0.46)
            onHovered: function(i) { root.pickerIndex = i }
            onChosen: function(name) { root.chooseDeck(name) }
          }

          // ---- settings -----------------------------------------------
          SettingsView {
            id: settingsView
            visible: root.mode === "settings"
            session: session
            foreground: root.foreground
            accent: Commons.Color.accent
            urgent: root.urgentColor
            fontFamily: root.fontFamily
            onSaveRequested: function(values) { root.saveSettings(values) }
            onCancelRequested: root.closeSettings()
          }

          Text {
            textFormat: Text.PlainText
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            text: root.footerText()
            color: (root.notice !== "" && root.noticeUrgent) ? root.urgentColor : root.foreground
            opacity: root.notice !== "" ? (root.noticeUrgent ? 0.95 : 0.75) : 0.4
            font.family: root.fontFamily
            font.pixelSize: Style.font.caption
            lineHeight: 1.15
          }
        }
      }
    }
  }
}
