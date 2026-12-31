import QtQuick
import QtMultimedia

// Loaded lazily only for cards that carry audio, so a text-only deck never
// pays for the multimedia backend. Plays a single clip on demand, or a face's
// clips in sequence (like Anki does when a card appears / is revealed).
Item {
  id: root

  property bool playing: false
  property string currentUri: ""
  property var queue: []
  property int _index: 0

  function playList(list) {
    var clean = []
    if (Array.isArray(list)) {
      for (var i = 0; i < list.length; i++) {
        var s = String(list[i] || "")
        if (s !== "") clean.push(s)
      }
    }
    root.queue = clean
    root._index = 0
    if (clean.length === 0) {
      root.stop()
      return
    }
    _playIndex(0)
  }

  function playOne(uri) {
    var s = String(uri || "")
    if (s === "") return
    root.queue = [s]
    root._index = 0
    _playIndex(0)
  }

  function _playIndex(i) {
    if (i < 0 || i >= root.queue.length) {
      root.stop()
      return
    }
    root._index = i
    var uri = String(root.queue[i] || "")
    root.currentUri = uri
    player.stop()
    player.source = uri
    player.play()
  }

  function stop() {
    root.queue = []
    root._index = 0
    root.currentUri = ""
    root.playing = false
    player.stop()
    player.source = ""
  }

  MediaPlayer {
    id: player
    audioOutput: AudioOutput {}

    onPlayingChanged: root.playing = player.playing

    onMediaStatusChanged: {
      if (player.mediaStatus !== MediaPlayer.EndOfMedia) return
      if (root._index + 1 < root.queue.length) root._playIndex(root._index + 1)
      else root.stop()
    }

    onErrorOccurred: function(error, errorString) {
      console.warn("[anki] audio error:", errorString || String(error))
      if (root._index + 1 < root.queue.length) root._playIndex(root._index + 1)
      else root.stop()
    }
  }
}
