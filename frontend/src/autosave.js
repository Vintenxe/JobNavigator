import api, { accountChanged, writeHeaders } from './api'

// Debounced saving for a screen that edits one stored row at a time.
//
// What is still owed is kept per row and merged, so picking a template right after typing sends
// both, not only the last. Requests of one screen go out one after the other: an older one can
// never land on top of a newer one. A save that failed stays owed, and goes with the next one,
// under what that one says.
//
// When something else replaces the row (a regenerated letter, an earlier version put back), the
// screen calls `forget`: a save that is still owed would put the replaced text back.
//
// A screen that was left may still have saves of a row in line when the row is opened again, so
// the line of one row is kept here, across screens: row id → its last save.
const lines = new Map()
const empty = (patch) => !Object.keys(patch).length
export function createSaver({ send, delay = 500, onChange = () => {}, onError = () => {} }) {
  const owed = new Map()      // row id → patch
  const sending = new Set()   // { id, patch }, in order, until answered
  let timer = null
  let chain = Promise.resolve(true)

  const flush = () => {
    clearTimeout(timer); timer = null
    for (const [id, patch] of owed) {
      owed.delete(id)
      const job = { id, patch }
      sending.add(job)
      const before = lines.get(id)
      const mine = chain = chain.then(() => before).then(async () => {
        if (empty(job.patch)) { sending.delete(job); return true }   // forgotten while it was in line
        try {
          await send(id, job.patch)
          sending.delete(job)
          onChange(true)
          return true
        } catch (e) {
          sending.delete(job)
          if (empty(job.patch)) return true   // forgotten while it was on its way: nobody misses it
          // A newer save of this row may be in line already. Owing this one again would send it
          // after that one, and put the older text back.
          const next = [...sending].find((j) => j.id === id)
          if (next) next.patch = { ...job.patch, ...next.patch }
          else owed.set(id, { ...job.patch, ...owed.get(id) })
          onChange(false)
          onError(e)
          return false
        } finally { if (lines.get(id) === mine) lines.delete(id) }
      })
      lines.set(id, mine)
    }
    return chain
  }
  const pending = (id) => Object.assign({}, ...[...sending].filter((job) => job.id === id).map((job) => job.patch), owed.get(id))
  return {
    // Save `patch` of row `id` after a pause in the edits.
    save(id, patch) {
      owed.set(id, { ...owed.get(id), ...patch })
      clearTimeout(timer)
      timer = setTimeout(flush, delay)
    },
    // Send what is owed now. Resolves, once everything has been answered, to whether it is stored.
    flush,
    // The same, without sending a save again that has just failed: for a preview, which nobody
    // asked for and which must not repeat the error.
    settle: () => (timer ? flush() : chain),
    // What of row `id` is not known to be stored, for a screen that loads the row again.
    pending,
    // Something else has replaced these fields of row `id`, or all of it: do not send them any more.
    // Returns what was dropped. A request already on its way cannot be called back; `settle` first.
    forget(id, ...keys) {
      const dropped = {}
      const rest = (patch) => Object.fromEntries(Object.entries(patch).filter(([k, v]) => {
        const goes = !keys.length || keys.includes(k)
        if (goes) dropped[k] = v
        return !goes
      }))
      for (const job of sending) if (job.id === id) job.patch = rest(job.patch)
      if (owed.has(id)) {
        owed.set(id, rest(owed.get(id)))
        if (empty(owed.get(id))) owed.delete(id)
      }
      if (!owed.size) { clearTimeout(timer); timer = null }
      return dropped
    },
    // The page is closing: hand what is not stored yet to the browser. False when some of it is too
    // much for that, and only staying on the page can save it.
    unload(path) {
      if (accountChanged()) return true      // a stale tab writes nothing
      let all = true
      for (const id of new Set([...[...sending].map((job) => job.id), ...owed.keys()])) {
        const patch = pending(id)
        if (empty(patch)) continue
        if (!sendOnUnload(path(id), JSON.stringify(patch))) { all = false; continue }
        owed.delete(id)
      }
      if (all) { clearTimeout(timer); timer = null }
      return all
    },
  }
}
// Test hook: forget the lines.
export function _resetSaveQueues() { lines.clear() }

// A PATCH that outlives the page. Browsers take at most 64 KB of these, all together.
const KEEPALIVE_MAX = 60_000
export function sendOnUnload(path, body) {
  if (new Blob([body]).size > KEEPALIVE_MAX) return false
  try {
    fetch(`${api.defaults.baseURL || '/api'}${path}`, { method: 'PATCH', headers: writeHeaders(), credentials: 'include', keepalive: true, body })
      .catch(() => { /* silent: the page is gone, there is nowhere to say it */ })
    return true
  } catch { return false }
}
