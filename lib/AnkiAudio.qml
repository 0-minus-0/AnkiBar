import QtQuick

// Plays a face's clips when a card appears (question) or is revealed (answer),
// and plays one section's clip when its play button is clicked. Loads
// QtMultimedia lazily only when the card actually has audio.
Item {
  id: root

  property var questionList: []
  property var answerList: []
  property bool revealed: false
  property bool hasCard: false
  readonly property bool hasAudio:
      (Array.isArray(questionList) && questionList.length > 0) ||
      (Array.isArray(answerList) && answerList.length > 0)
  readonly property string playingUri: loader.item ? loader.item.currentUri : ""
  readonly property bool playing: loader.item ? loader.item.playing : false
  property bool _wantPlay: false
  property string _wantUri: ""

  Loader {
    id: loader
    active: root.hasAudio
    source: Qt.resolvedUrl("CardAudio.qml")
    onLoaded: {
      if (root._wantUri !== "" && item) {
        var uri = root._wantUri
        root._wantUri = ""
        root._wantPlay = false
        item.playOne(uri)
      } else if (root._wantPlay && item) {
        root._wantPlay = false
        root._playNow()
      }
    }
  }

  function playFace() {
    root._wantUri = ""
    root._wantPlay = true
    if (loader.item && root.hasAudio) {
      root._wantPlay = false
      root._playNow()
    }
  }

  function _playNow() {
    if (!loader.item) return
    loader.item.playList(root.revealed ? root.answerList : root.questionList)
  }

  // Play one specific section clip (the play button next to WORD/SENTENCE).
  function playUri(uri) {
    var s = String(uri || "")
    if (s === "") return
    root._wantUri = s
    if (loader.item) {
      root._wantUri = ""
      loader.item.playOne(s)
    }
  }

  function replay() {
    if (root.hasAudio) root.playFace()
  }

  function stop() {
    root._wantPlay = false
    root._wantUri = ""
    if (loader.item) loader.item.stop()
  }

  onHasAudioChanged: if (!root.hasAudio) root.stop()
}
