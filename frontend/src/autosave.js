import api, { accountChanged, writeHeaders } from './api'

// Debounced saving for a screen that edits one stored row at a time.
//
// What is still owed is kept per row and merged, so picking a template right after typing sends
// both, not only the last. Requests of one screen go out one after the other: an older one can
// never land on top of a newer one. A save that failed stays owed, and goes with the next one.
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
      chain = chain.then(async () => {
        try {
          await send(id, patch)
          sending.delete(job)
          onChange(true)
          return true
        } catch (e) {
          sending.delete(job)
          owed.set(id, { ...patch, ...owed.get(id) })
          onChange(false)
          onError(e)
          return false
        }
      })
    }
    return chain
  }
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
    // The page is closing: hand what is not stored yet to the browser. False when some of it is too
    // much for that, and only staying on the page can save it.
    unload(path) {
      if (accountChanged()) return true      // a stale tab writes nothing
      let all = true
      for (const id of new Set([...[...sending].map((job) => job.id), ...owed.keys()])) {
        const body = JSON.stringify(Object.assign({}, ...[...sending].filter((job) => job.id === id).map((job) => job.patch), owed.get(id)))
        if (!sendOnUnload(path(id), body)) { all = false; continue }
        owed.delete(id)
      }
      if (all) { clearTimeout(timer); timer = null }
      return all
    },
  }
}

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
