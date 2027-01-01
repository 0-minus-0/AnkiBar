import QtQuick
import Quickshell
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "lib"
import "lib/Format.js" as Format

// Bar widget + popup panel. The glyph shows today's waiting count for the
// active deck; clicking opens a compact review session backed by the same
// AnkiConnect bridge the fullscreen overlay uses.
Panel {
  id: root
  moduleName: "0m0.ankibar"
  ipcTarget: "0m0.ankibar"

  readonly property string pluginDir: decodeURIComponent(String(Qt.resolvedUrl(".")).replace(/^file:\/\//, "")).replace(/\/$/, "")
  readonly property bool showCount: root.setting("showCount", true) !== false
  readonly property color foreground: bar ? bar.foreground : Commons.Color.foreground
  readonly property color urgent: bar ? bar.urgent : Commons.Color.urgent
  readonly property string fontFamily: bar ? bar.fontFamily : Style.font.family
  readonly property bool darkTheme: {
    var c = Commons.Color.menu.background
    if (!c) return false
    return (0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b) < 0.5
  }
  readonly property int panelContentWidth: Style.space(440)
  readonly property int panelContentHeight: root.mode === "review" ? Style.space(520) : Style.space(600)
  readonly property int pending: session.pending

  property string mode: "review"       // "review" | "decks" | "settings"
  property int pickerIndex: 0
  property string notice: ""
  property bool noticeUrgent: false
  property double _now: Date.now()

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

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
    if (root.mode === "settings") return "tab move · enter test/save · esc back"
    if (root.mode === "decks") return "↑↓ choose · enter switch · esc back"
    if (session.loading) return "esc close"
    if (!session.connected || session.error !== "")
      return "s settings · r retry · esc close"
    if (!session.hasCard)
      return "d decks · y sync · r refresh · s settings · esc close"
    var scrollHint = root.faceScrollable() ? "↑↓ scroll · " : ""
    if (session.revealed) {
      var top = ["1–4 grade", "space good"]
      if (session.canUndo) top.push("u undo")
      return top.join(" · ") + "\n" + scrollHint + "d decks · y sync · f fullscreen · s settings"
    }
    if (session.canUndo) return "space reveal · u undo\n" + scrollHint + "d decks · y sync · f fullscreen · s settings"
    return "space reveal · " + scrollHint + "d decks · y sync\n" + "f fullscreen · s settings · esc close"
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
      if (root.bar && root.bar.shell && typeof root.bar.shell.updateEntryInline === "function")
        root.bar.shell.updateEntryInline(root.moduleName, r.entry)
      root.mode = "review"
      session.refresh()
      root.showNotice("Settings saved", false)
      Qt.callLater(function() { keyCatcher.forceActiveFocus() })
    })
  }

  function switchToOverlay() {
    session.prepareHandoff(function(err) {
      root.close()
      if (root.bar && typeof root.bar.run === "function")
        root.bar.run("omarchy-shell shell toggle 0m0.ankibar")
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
    return Math.max(44, Math.round(faceScroll.height * 0.18))
  }

  function scrollFaceBy(dy) {
    if (!root.faceScrollable()) return
    var maxY = Math.max(0, faceScroll.contentHeight - faceScroll.height)
    faceScroll.contentY = Math.max(0, Math.min(maxY, faceScroll.contentY + dy))
  }

  function scrollFacePage(dir) {
    root.scrollFaceBy(dir * Math.max(40, Math.round(faceScroll.height * 0.85)))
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
    if (root.mode === "decks") {
      var chosen = session.decks ? session.decks[root.pickerIndex] : null
      if (chosen) root.chooseDeck(chosen.name)
      return
    }
    if (session.loading) return
    if (!session.connected || session.error !== "") { session.openSession(); return }
    if (session.hasCard) session.activate()
  }

  function grade(ease) {
    if (!session.hasCard || !session.revealed) return
    session.answer(ease)
  }

  function textKey(t) {
    var k = String(t || "").toLowerCase()
    if (root.mode === "settings") return
    if (root.mode === "decks") {
      if (k === "d") root.closeDecks()
      return
    }
    if (k === "1") root.grade(1)
    else if (k === "2") root.grade(2)
    else if (k === "3") root.grade(3)
    else if (k === "4") root.grade(4)
    else if (k === "u") { if (session.canUndo) session.undo() }
    else if (k === "d") root.openDecks()
    else if (k === "y") session.sync(true)
    else if (k === "r") { root.notice = ""; session.refresh() }
    else if (k === "p") audio.replay()
    else if (k === "f") root.switchToOverlay()
    else if (k === "s") root.openSettings()
  }

  // -------------------------------------------------------------- session
  AnkiSession {
    id: session
    pluginDir: root.pluginDir
    pollWhenClosed: true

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

  onOpenedChanged: {
    if (root.opened) {
      root.mode = "review"
      root.pickerIndex = 0
      root.notice = ""
      session.active = true
      session.openSession()
    } else {
      root.mode = "review"
      session.active = false
      session.closeSurface()
      audio.stop()
    }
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

  // ------------------------------------------------------------- bar icon
  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: root.showCount && root.pending > 0 ? "󰘸 " + root.pending : "󰘸"
    fontSize: Style.bar.iconFont
    dimmed: root.pending === 0 || !session.connected || session.error !== ""
    tooltipText: !session.connected
        ? "AnkiBar — offline"
        : (root.pending > 0 ? "AnkiBar — " + root.pending + " due" : "AnkiBar — nothing due")
    onPressed: function(buttonCode) { root.toggle() }
  }

  // ---------------------------------------------------------------- popup
  KeyboardPanel {
    id: panel
    anchorItem: button
    owner: root
    bar: root.bar
    open: root.opened
    focusTarget: keyCatcher
    contentWidth: panel.fittedContentWidth(root.panelContentWidth)
    contentHeight: panel.fittedContentHeight(root.panelContentHeight, Style.space(650))

    Item {
      id: panelKeys
      anchors.fill: parent

      // PanelKeyCatcher handles arrows / j / k and consumes them; page keys
      // bubble up to this wrapper because it leaves them unaccepted.
      Keys.onPressed: function(event) {
        if (root.mode !== "review") return
        if (event.key === Qt.Key_PageDown) { root.scrollFacePage(1); event.accepted = true }
        else if (event.key === Qt.Key_PageUp) { root.scrollFacePage(-1); event.accepted = true }
        else if (event.key === Qt.Key_Home) { faceScroll.contentY = 0; event.accepted = true }
        else if (event.key === Qt.Key_End) {
          faceScroll.contentY = Math.max(0, faceScroll.contentHeight - faceScroll.height)
          event.accepted = true
        }
      }

      PanelKeyCatcher {
        id: keyCatcher
        anchors.fill: parent
        blocked: root.mode === "settings"

      onActivateRequested: function(modifiers) { root.activate() }
      onCloseRequested: {
        if (root.mode === "settings") root.closeSettings()
        else if (root.mode === "decks") root.closeDecks()
        else root.close()
      }
      onTabRequested: function(direction) { root.switchPanel(direction) }
      onMoveRequested: function(dx, dy) {
        if (root.mode === "decks") root.movePicker(dy !== 0 ? dy : dx)
        else if (root.mode === "review" && dy !== 0) root.scrollFaceBy(dy * root.faceScrollStep())
      }
      onTextKey: function(t, modifiers) { root.textKey(t) }

      Item {
        id: column
        anchors.fill: parent

        PanelHero {
          id: hero
          anchors.top: parent.top
          anchors.left: parent.left
          anchors.right: parent.right
          title: "AnkiBar"
          meta: Format.heroMeta(session, true)
          foreground: root.foreground
          fontFamily: root.fontFamily

          iconComponent: Component {
            Text {
              textFormat: Text.PlainText
              text: "󰘸"
              color: root.foreground
              font.family: root.fontFamily
              font.pixelSize: Style.font.display
            }
          }

          trailingControl: Component {
            Row {
              spacing: Style.spacing.md

              Text {
                textFormat: Text.PlainText
                anchors.verticalCenter: parent.verticalCenter
                text: "󰒓"
                color: root.foreground
                opacity: 0.55
                font.family: root.fontFamily
                font.pixelSize: Style.font.body
                MouseArea {
                  anchors.fill: parent
                  anchors.margins: -4
                  hoverEnabled: true
                  cursorShape: Qt.PointingHandCursor
                  onClicked: root.mode === "settings" ? root.closeSettings() : root.openSettings()
                }
              }

              Text {
                textFormat: Text.PlainText
                anchors.verticalCenter: parent.verticalCenter
                visible: session.answered > 0
                text: session.answered + " done"
                color: root.foreground
                opacity: 0.5
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
              }

              Text {
                textFormat: Text.PlainText
                anchors.verticalCenter: parent.verticalCenter
                text: String(root.pending)
                color: root.pending > 0 ? Commons.Color.accent : root.foreground
                opacity: root.pending > 0 ? 1.0 : 0.4
                font.family: root.fontFamily
                font.pixelSize: Style.font.title
                font.bold: true
              }
            }
          }
        }

        PanelSeparator {
          id: separator
          anchors.top: hero.bottom
          anchors.topMargin: Style.space(12)
          anchors.left: parent.left
          anchors.right: parent.right
          foreground: root.foreground
        }

        Item {
          id: sectionRow
          anchors.top: separator.bottom
          anchors.topMargin: Style.space(12)
          anchors.left: parent.left
          anchors.right: parent.right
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
            color: session.syncStatus === "error" ? root.urgent : root.foreground
            opacity: session.syncStatus === "error" ? 0.9 : 0.45
            font.family: root.fontFamily
            font.pixelSize: Style.font.caption
          }
        }

        Text {
          id: footer
          anchors.bottom: parent.bottom
          anchors.left: parent.left
          anchors.right: parent.right
          height: Style.space(34)
          verticalAlignment: Text.AlignBottom
          textFormat: Text.PlainText
          horizontalAlignment: Text.AlignHCenter
          wrapMode: Text.Wrap
          text: root.footerText()
          color: (root.notice !== "" && root.noticeUrgent) ? root.urgent : root.foreground
          opacity: root.notice !== "" ? (root.noticeUrgent ? 0.95 : 0.75) : 0.4
          font.family: root.fontFamily
          font.pixelSize: Style.font.caption
          lineHeight: 1.15
        }


        Item {
          id: body
          anchors.top: sectionRow.bottom
          anchors.topMargin: Style.space(12)
          anchors.left: parent.left
          anchors.right: parent.right
          anchors.bottom: footer.top
          anchors.bottomMargin: Style.space(10)

        Text {
          visible: root.mode === "review" && session.loading
          anchors.verticalCenter: parent.verticalCenter
          anchors.left: parent.left
          anchors.right: parent.right
          horizontalAlignment: Text.AlignHCenter
          textFormat: Text.PlainText
          wrapMode: Text.Wrap
          text: "Reading your Anki deck…"
          color: root.foreground
          opacity: 0.55
          font.family: root.fontFamily
          font.pixelSize: Style.font.body
          topPadding: Style.space(18)
          bottomPadding: Style.space(18)
        }

        Column {
          visible: root.mode === "review" && !session.loading
                   && (!session.connected || session.error !== "")
          anchors.verticalCenter: parent.verticalCenter
          anchors.left: parent.left
          anchors.right: parent.right
          spacing: Style.space(6)
          topPadding: Style.space(8)
          bottomPadding: Style.space(8)

          Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            textFormat: Text.PlainText
            text: "Cannot reach Anki"
            color: root.urgent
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
            opacity: 0.65
            font.family: root.fontFamily
            font.pixelSize: Style.font.bodySmall
            lineHeight: 1.15
          }
        }

        Column {
          visible: root.mode === "review" && !session.loading && session.connected
                   && session.error === "" && !session.hasCard
          anchors.verticalCenter: parent.verticalCenter
          anchors.left: parent.left
          anchors.right: parent.right
          spacing: Style.space(4)
          topPadding: Style.space(10)
          bottomPadding: Style.space(10)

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
            font.pixelSize: Style.font.bodySmall
            lineHeight: 1.2
          }
        }


          Item {
            id: reviewArea
            anchors.fill: parent
            visible: root.mode === "review" && session.hasCard

          Item {
            id: faceArea
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: reviewButtons.top
            anchors.bottomMargin: Style.space(12)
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
                fontSize: session.revealed ? Style.font.body : Style.font.subtitle
                labelSize: Math.max(9, Math.round(Style.font.bodySmall * 0.82))
                fontScale: 0.68
                maxImageWidth: Math.min(Style.space(320), Math.round(root.panelContentWidth * 0.72))
                maxImageHeight: Style.space(200)
                blockSpacing: Style.space(6)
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
              height: Style.space(22)
              visible: faceScroll.contentHeight > faceArea.height + 1
                       && faceScroll.contentY < faceScroll.contentHeight - faceArea.height - 1
              gradient: Gradient {
                GradientStop { position: 0.0; color: "transparent" }
                GradientStop { position: 1.0; color: Commons.Color.menu.background }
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
              width: 3
              height: Math.max(22, Math.round(faceArea.height * faceArea.height / Math.max(1, faceScroll.contentHeight)))
              radius: 1.5
              color: root.foreground
              opacity: 0.35
            }
          }


            Item {
              id: reviewButtons
              anchors.left: parent.left
              anchors.right: parent.right
              anchors.bottom: parent.bottom
              height: Math.max(showAnswerButton.visible ? showAnswerButton.implicitHeight : 0,
                               gradeButtons.visible ? gradeButtons.implicitHeight : 0)

          Button {
            id: showAnswerButton
            visible: root.mode === "review" && session.hasCard && !session.revealed
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            text: "Show answer"
            bordered: true
            foreground: root.foreground
            accent: Commons.Color.accent
            fontFamily: root.fontFamily
            fontSize: Style.font.body
            onClicked: session.reveal()
          }


          GradeButtons {
            id: gradeButtons
            visible: root.mode === "review" && session.hasCard && session.revealed
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            labels: session.hasCard ? (session.current.nextReviews || []) : []
            foreground: root.foreground
            urgent: root.urgent
            fontFamily: root.fontFamily
            fontSize: Style.font.bodySmall
            captionSize: Style.font.caption
            enabled: !session.busy && !session.syncInFlight
            onGraded: function(ease) { root.grade(ease) }
          }

            }
          }

          DeckPicker {
            visible: root.mode === "decks"
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            decks: session.decks
            currentDeck: session.deck
            selectedIndex: root.pickerIndex
            foreground: root.foreground
            accent: Commons.Color.accent
            fontFamily: root.fontFamily
            compact: true
            maxListHeight: Style.space(380)
            onHovered: function(i) { root.pickerIndex = i }
            onChosen: function(name) { root.chooseDeck(name) }
          }


          Flickable {
            id: settingsFlick
            visible: root.mode === "settings"
            anchors.fill: parent
            clip: true
            contentWidth: width
            contentHeight: settingsView.implicitHeight
            interactive: contentHeight > height
            boundsBehavior: Flickable.StopAtBounds

            SettingsView {
              id: settingsView
              width: settingsFlick.width
              session: session
              foreground: root.foreground
              accent: Commons.Color.accent
              urgent: root.urgent
              fontFamily: root.fontFamily
              compact: true
              onSaveRequested: function(values) { root.saveSettings(values) }
              onCancelRequested: root.closeSettings()
            }

          }
        }
      }
      }
    }
  }
}
