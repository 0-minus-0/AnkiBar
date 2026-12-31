.pragma library

var SEP = "  ·  "

function heroMeta(s, compact) {
  if (!s) return ""
  if (s.loading) return "Reading from Anki…"
  if (!s.connected) return "Offline"
  if (s.error !== "") return "Problem talking to Anki"
  if (s.deck === "") return "No decks with cards"
  var label = s.deckIsAll ? "All decks" : s.deck
  var c = s.counts || {}
  var sep = compact ? "  ·  " : SEP
  if (!s.hasCard) {
    if (Number(c.pending || 0) > 0) return label + sep + "reading…"
    return label + sep + "all caught up"
  }
  var parts = [label, Number(c.pending || 0) + " due"]
  if (!compact && Number(c.new || 0) > 0) parts.push(Number(c.new) + " new")
  return parts.join(sep)
}

function breakdown(c) {
  c = c || {}
  var parts = []
  if (Number(c.review || 0) > 0) parts.push(Number(c.review) + " review")
  if (Number(c.learn || 0) > 0) parts.push(Number(c.learn) + " learning")
  if (Number(c.new || 0) > 0) parts.push(Number(c.new) + " new")
  return parts.join(SEP)
}

function syncText(status, atMs, nowMs) {
  if (status === "syncing") return "Syncing…"
  if (status === "error") return "Sync failed"
  if (status === "ok") {
    if (!atMs) return "Synced"
    var secs = Math.max(0, Math.round((nowMs - atMs) / 1000))
    if (secs < 45) return "Synced just now"
    var mins = Math.round(secs / 60)
    if (mins < 60) return "Synced " + mins + "m ago"
    var hours = Math.round(mins / 60)
    if (hours < 24) return "Synced " + hours + "h ago"
    return "Synced"
  }
  return ""
}
