import QtQuick
import Quickshell
import Quickshell.Io

// One review session on top of the Python AnkiConnect bridge. Owns the
// stdio JSON-RPC process, the current card, reveal state, undo capability,
// sync status, and the polling timers. Both the bar panel and the fullscreen
// overlay instantiate one of these; Anki remains the single source of truth.
Item {
  id: root
  visible: false

  property string pluginDir: ""
  property bool active: false              // whether a surface is currently showing
  property bool pollWhenClosed: false      // the bar widget keeps the badge fresh

  // ---- data from the bridge -------------------------------------------
  property bool ready: false
  property bool loading: false
  property bool busy: false                // answer / undo / deck switch / refresh in flight
  property bool connected: true
  property string error: ""                // fatal error while opening or refreshing
  property string actionError: ""          // last failed action, shown as a notice
  property string endpoint: ""
  property var config: ({ "endpoint": "", "apiKey": "", "defaultDeck": "" })
  property string deck: ""
  property var decks: []
  property var counts: ({ "new": 0, "learn": 0, "review": 0, "pending": 0, "total": 0 })
  property var current: null
  property int remaining: 0
  property int answered: 0
  property bool canUndo: false
  property int reviewedToday: 0
  property bool revealed: false
  property string syncStatus: "idle"       // idle | syncing | ok | error
  property string syncMessage: ""
  property double syncAt: 0
  property var settings: ({
    "autoSync": true, "syncOnClose": true, "syncIdleSeconds": 60,
    "activePollSeconds": 30, "idlePollSeconds": 60, "showCount": true
  })

  property bool sessionOpen: false
  property bool syncInFlight: false

  readonly property bool hasCard: root.current !== null && root.current !== undefined
  readonly property int pending: root.counts ? Number(root.counts.pending || 0) : 0
  readonly property bool deckIsAll: root.deck === "__all__"
  readonly property string deckLabel: root.deckIsAll ? "All decks" : root.deck

  // ---- JSON-RPC plumbing ----------------------------------------------
  property int _uid: 0
  property var _pending: ({})
  property bool _started: false
  property bool _booting: false
  property var _queue: []

  signal failed(string message)
  signal cardChanged()
  signal syncFinished(bool ok, string message)

  Process {
    id: proc
    stdinEnabled: true
    stdout: SplitParser {
      onRead: function(line) { root._handleLine(line) }
    }
    stderr: SplitParser {
      onRead: function(line) {
        var text = String(line).trim()
        if (text !== "") console.warn("[anki]", text)
      }
    }
    onStarted: {
      root._started = true
      root._booting = false
      var queued = root._queue
      root._queue = []
      for (var i = 0; i < queued.length; i++) {
        try { proc.write(queued[i]) } catch (err) { console.warn("[anki] write failed:", err) }
      }
    }
    onExited: function(code) {
      root._started = false
      root._booting = false
      root._queue = []
      root._failAll("Anki bridge exited (" + code + ")")
    }
  }

  function _failAll(message) {
    var pending = root._pending
    root._pending = ({})
    for (var id in pending) {
      if (typeof pending[id] === "function") pending[id](message, null)
    }
  }

  function _boot() {
    if (root._started || root._booting) return
    if (!root.pluginDir) return
    root._booting = true
    try {
      proc.stdinEnabled = true
      proc.command = ["/usr/bin/python3", root.pluginDir + "/bin/anki_backend.py"]
      proc.workingDirectory = root.pluginDir
      proc.running = true
    } catch (err) {
      root._booting = false
      console.warn("[anki] could not start bridge:", err)
      root._failAll("Could not start the Anki bridge")
    }
  }

  function _call(method, params, cb) {
    if (!root._started) root._boot()
    root._uid += 1
    var id = String(root._uid)
    if (typeof cb === "function") root._pending[id] = cb
    var line = JSON.stringify({ id: id, method: method, params: params || ({}) }) + "\n"
    if (root._started) {
      try { proc.write(line) } catch (err) {
        console.warn("[anki] write failed:", err)
        var fn = root._pending[id]
        delete root._pending[id]
        if (typeof fn === "function") fn("Could not reach the Anki bridge", null)
      }
    } else {
      root._queue.push(line)
    }
  }

  function _handleLine(line) {
    var text = String(line || "").trim()
    if (text === "") return
    var msg = null
    try { msg = JSON.parse(text) } catch (err) { return }
    if (!msg || msg.id === undefined || msg.id === null) return
    var id = String(msg.id)
    var cb = root._pending[id]
    if (typeof cb !== "function") return
    delete root._pending[id]
    if (msg.error) cb(msg.error.message || "Anki bridge error", null)
    else cb(null, msg.result)
  }

  // ---- applying bridge payloads ---------------------------------------
  function _applySettings(s) {
    if (s && typeof s === "object") root.settings = s
  }

  function _applyMeta(r) {
    root.connected = r.connected !== false
    root.endpoint = r.endpoint || root.endpoint
    if (r.config && typeof r.config === "object") root.config = r.config
    root._applySettings(r.settings)
  }

  function _applyState(r, forceCard) {
    var prevId = root.hasCard ? root.current.cardId : null
    root.ready = true
    root._applyMeta(r)
    root.deck = r.deck || ""
    root.decks = Array.isArray(r.decks) ? r.decks : []
    root.counts = r.counts || root.counts
    root.reviewedToday = Number(r.reviewedToday || 0)
    root.remaining = Number(r.remaining || 0)
    root.current = r.current || null
    root.answered = Number(r.answered || 0)
    root.canUndo = !!r.canUndo
    if (r.sync && r.sync.state && r.sync.state !== "syncing") {
      root.syncStatus = r.sync.state
      root.syncMessage = r.sync.message || ""
      root.syncAt = Number(r.sync.at || 0)
    }
    var newId = root.hasCard ? root.current.cardId : null
    if (forceCard === true || newId !== prevId) {
      root.revealed = r.handoffRevealed === true
      root.cardChanged()
    }
  }

  // ---- public operations ----------------------------------------------
  function poll() {
    if (root.busy) return
    root._call("summary", {}, function(err, r) {
      if (err || !r) {
        root.connected = false
        if (!root.sessionOpen) root.error = err || "Anki bridge error"
        return
      }
      root._applyMeta(r)
      if (r.connected === false) {
        root.connected = false
        if (!root.sessionOpen) root.error = r.error || "Anki is not reachable"
        return
      }
      if (!root.sessionOpen) {
        root.error = ""
        root.deck = r.deck || ""
        root.decks = Array.isArray(r.decks) ? r.decks : []
        root.counts = r.counts || root.counts
        root.reviewedToday = Number(r.reviewedToday || 0)
        root.remaining = 0
        root.current = null
        root.answered = 0
        root.canUndo = false
      }
    })
  }

  function openSession() {
    root.sessionOpen = true
    root.loading = true
    root.error = ""
    root.actionError = ""
    root.revealed = false
    root.current = null
    root.answered = 0
    root.canUndo = false
    root._call("open_session", {}, function(err, r) {
      root.loading = false
      if (err || !r) {
        root.connected = false
        root.error = err || "Could not open the Anki session"
        root.current = null
        return
      }
      root.error = ""
      root._applyState(r, true)
    })
  }

  function refresh() {
    if (root.busy || root.syncInFlight) return
    if (!root.connected || root.error !== "") {
      // Reopening recovers from an offline or error state.
      root.openSession()
      return
    }
    root.busy = true
    root._call("refresh", {}, function(err, r) {
      root.busy = false
      if (err || !r) {
        root.connected = false
        root.error = err || "Refresh failed"
        root.actionError = root.error
        root.failed(root.actionError)
        return
      }
      root.error = ""
      root._applyState(r, false)
    })
  }

  function reveal() {
    if (!root.hasCard || root.revealed || root.loading) return
    root.revealed = true
    root.cardChanged()
  }

  function activate() {
    if (root.loading || root.busy) return
    if (!root.hasCard) return
    if (!root.revealed) root.reveal()
    else root.answer(3)
  }

  function answer(ease) {
    if (root.busy || root.syncInFlight) return
    if (!root.hasCard || !root.revealed) return
    root.busy = true
    root.actionError = ""
    root._call("answer", { ease: ease }, function(err, r) {
      root.busy = false
      if (err || !r) {
        root.actionError = err || "Answer failed"
        root.failed(root.actionError)
        return
      }
      root.error = ""
      root._applyState(r, false)
      root._scheduleSync()
    })
  }

  function undo() {
    if (root.busy || root.syncInFlight || !root.canUndo) return
    root.busy = true
    root.actionError = ""
    root._call("undo", {}, function(err, r) {
      root.busy = false
      if (err || !r) {
        root.actionError = err || "Undo failed"
        root.failed(root.actionError)
        return
      }
      root.error = ""
      root._applyState(r, false)
    })
  }

  function selectDeck(name) {
    if (root.busy || root.syncInFlight || !name) return
    root.busy = true
    root._call("select_deck", { deck: name }, function(err, r) {
      root.busy = false
      if (err || !r) {
        root.actionError = err || "Could not switch deck"
        root.failed(root.actionError)
        return
      }
      root.error = ""
      root._applyState(r, true)
    })
  }

  function sync(manual) {
    if (root.syncInFlight) return
    root.syncInFlight = true
    root.syncStatus = "syncing"
    root.syncMessage = ""
    root._call("sync", {}, function(err, r) {
      root.syncInFlight = false
      if (err || !r) {
        root.syncStatus = "error"
        root.syncMessage = err || "Sync failed"
        root.actionError = root.syncMessage
        root.syncFinished(false, root.syncMessage)
        return
      }
      root.syncStatus = "ok"
      root.syncMessage = ""
      root.syncAt = Number((r.sync && r.sync.at) || 0)
      root.syncFinished(true, "")
    })
  }

  // ---- settings & surface handoff -------------------------------------
  function prepareHandoff(cb) {
    var cid = root.hasCard ? root.current.cardId : null
    root._call("handoff", { cardId: cid, revealed: root.revealed }, function(err, _r) {
      if (typeof cb === "function") cb(err || "")
    })
  }

  function testConnection(endpoint, apiKey, cb) {
    root._call("test_connection", { endpoint: endpoint, apiKey: apiKey }, function(err, r) {
      if (typeof cb === "function") cb(err, r)
    })
  }

  function saveSettings(values, cb) {
    root._call("save_settings", { values: values }, function(err, r) {
      if (err || !r) {
        if (typeof cb === "function") cb(err || "Could not save settings", null)
        return
      }
      if (r.config && typeof r.config === "object") root.config = r.config
      if (r.settings && typeof r.settings === "object") root._applySettings(r.settings)
      root.endpoint = (r.config && r.config.endpoint) || root.endpoint
      if (typeof cb === "function") cb(null, r)
    })
  }

  function _scheduleSync() {
    if (!root.settings.autoSync) return
    if (Number(root.settings.syncIdleSeconds || 0) <= 0) return
    syncDebounce.restart()
  }

  function _autoSync() {
    if (!root.settings.autoSync || !root.connected || root.answered <= 0) return
    if (!root.sessionOpen) return
    if (root.syncInFlight) { syncDebounce.restart(); return }
    root.sync(false)
  }

  function closeSurface() {
    var wasOpen = root.sessionOpen
    root.active = false
    root.sessionOpen = false
    syncDebounce.stop()
    if (!wasOpen) return
    if (root.settings.autoSync && root.settings.syncOnClose && root.answered > 0 && root.connected) {
      if (!root.syncInFlight) root.sync(false)
    }
  }

  // ---- timers ----------------------------------------------------------
  Timer {
    id: idleTimer
    interval: Math.max(10, Number(root.settings.idlePollSeconds || 60)) * 1000
    repeat: true
    triggeredOnStart: true
    running: root.pollWhenClosed && !root.active
    onTriggered: root.poll()
  }

  Timer {
    id: activeTimer
    interval: Math.max(5, Number(root.settings.activePollSeconds || 30)) * 1000
    repeat: true
    running: root.active && root.sessionOpen && root.connected && !root.loading && !root.syncInFlight && !root.busy
    onTriggered: root.refresh()
  }

  Timer {
    id: syncDebounce
    interval: Math.max(5, Number(root.settings.syncIdleSeconds || 60)) * 1000
    repeat: false
    onTriggered: root._autoSync()
  }
}
