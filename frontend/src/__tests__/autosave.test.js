// The résumé editor's saving: nothing the user typed may be lost to a second edit, a slow or
// failed request, or a closed tab.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { _resetPageAccount, bindPageAccount, markAccountChanged } from '../api'
import { _resetSaveQueues, createSaver } from '../autosave'

beforeEach(() => { vi.useFakeTimers(); _resetPageAccount(); _resetSaveQueues() })
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals() })
const tick = (ms) => vi.advanceTimersByTimeAsync(ms)

describe('createSaver', () => {
  it('a template picked right after typing does not replace the edit', async () => {
    const send = vi.fn().mockResolvedValue()
    const s = createSaver({ send })
    s.save('r1', { json_data: { summary: 'new' } })
    await tick(200)
    s.save('r1', { template: 'inter' })
    await tick(499); expect(send).not.toHaveBeenCalled()
    await tick(1)
    expect(send.mock.calls).toEqual([['r1', { json_data: { summary: 'new' }, template: 'inter' }]])
  })
  it('the latest value of a field wins, and two rows never mix', async () => {
    const send = vi.fn().mockResolvedValue()
    const s = createSaver({ send })
    s.save('a', { json_data: 1 }); s.save('a', { json_data: 2 }); s.save('b', { json_data: 9 })
    await s.flush()
    expect(send.mock.calls).toEqual([['a', { json_data: 2 }], ['b', { json_data: 9 }]])
  })
  it('flush waits for a request already on the wire, and sends the next one only after it', async () => {
    const log = []
    let release
    const send = vi.fn((id, p) => { log.push(`start ${p.n}`); return p.n === 1 ? new Promise((r) => { release = () => { log.push('end 1'); r() } }) : Promise.resolve() })
    const s = createSaver({ send })
    s.save('r', { n: 1 }); await tick(500)
    s.save('r', { n: 2 })
    let done = false
    const p = s.flush().then((ok) => { done = ok })
    await tick(0)
    expect(done).toBe(false)
    expect(log).toEqual(['start 1'])
    release(); await p
    expect(log).toEqual(['start 1', 'end 1', 'start 2'])
    expect(done).toBe(true)
  })
  it('a failed save is reported, and goes with the next one', async () => {
    const send = vi.fn().mockRejectedValueOnce(new Error('offline')).mockResolvedValue()
    const onError = vi.fn(), onChange = vi.fn()
    const s = createSaver({ send, onError, onChange })
    s.save('r', { json_data: 'x', template: 'old' })
    expect(await s.flush()).toBe(false)
    expect(onError).toHaveBeenCalledTimes(1)
    s.save('r', { template: 'new' })
    expect(await s.flush()).toBe(true)
    expect(send.mock.calls[1]).toEqual(['r', { json_data: 'x', template: 'new' }])
    expect(onChange.mock.calls).toEqual([[false], [true]])
  })
  it('settle sends an edit that is waiting, and does not repeat a save that failed', async () => {
    const send = vi.fn().mockRejectedValue(new Error('offline'))
    const s = createSaver({ send })
    expect(await s.settle()).toBe(true)
    s.save('r', { a: 1 })
    expect(await s.settle()).toBe(false)
    expect(await s.settle()).toBe(false)
    expect(send).toHaveBeenCalledTimes(1)
  })
})

describe('a failed save and a newer one', () => {
  // Stores like the server; the first request is answered by hand.
  const server = () => {
    const stored = {}; let answer
    const first = new Promise((ok, no) => { answer = { ok, fail: () => no(new Error('502')) } })
    const send = vi.fn(async (id, patch) => { if (send.mock.calls.length === 1) await first; Object.assign(stored, patch) })
    return { stored, send, answer }
  }
  it('never puts the older text back over the newer one', async () => {
    const { stored, send, answer } = server()
    const s = createSaver({ send })
    s.save('r', { doc: 'v1' }); s.flush(); await tick(0)
    s.save('r', { doc: 'v2' }); const done = s.flush()
    answer.fail(); expect(await done).toBe(true)
    await s.flush()                      // leaving the editor, a download
    s.save('r', { template: 'inter' }); await s.flush()
    expect(stored).toEqual({ doc: 'v2', template: 'inter' })
    expect(send.mock.calls.map((c) => c[1])).toEqual([{ doc: 'v1' }, { doc: 'v2' }, { template: 'inter' }])
  })
  it('sends what only the failed one carried with the next, which keeps its own values', async () => {
    const { stored, send, answer } = server()
    const s = createSaver({ send })
    s.save('r', { doc: 'v1', template: 'inter' }); s.flush(); await tick(0)
    s.save('r', { doc: 'v2' }); s.flush()
    s.save('other', { doc: 'o' }); s.flush()
    s.save('r', { doc: 'v3' }); const done = s.flush()
    answer.fail(); await done
    expect(send.mock.calls.slice(1)).toEqual([['r', { doc: 'v2', template: 'inter' }], ['other', { doc: 'o' }], ['r', { doc: 'v3' }]])
    expect(stored).toEqual({ doc: 'v3', template: 'inter' })
  })
  it('the editor opened again waits for the saves of the one that was left', async () => {
    const { stored, send, answer } = server()
    const left = createSaver({ send }), reopened = createSaver({ send })
    left.save('r', { doc: 'v1' }); left.flush(); await tick(0)
    left.save('r', { doc: 'v2' }); left.flush()          // on leaving
    reopened.save('r', { doc: 'v3' }); const done = reopened.flush()
    await tick(0); expect(send).toHaveBeenCalledTimes(1)
    answer.fail(); await done
    expect(stored).toEqual({ doc: 'v3' })
  })
})

describe('closing the page', () => {
  const path = (id) => `/resumes/${id}`
  it('sends what is owed and what has not been answered, once', async () => {
    const fetch = vi.fn().mockResolvedValue({}); vi.stubGlobal('fetch', fetch)
    bindPageAccount('acc')
    const s = createSaver({ send: () => new Promise(() => {}) })
    s.save('r', { json_data: 'typed' }); await tick(500)
    s.save('r', { template: 't' })
    expect(s.unload(path)).toBe(true)
    expect(fetch).toHaveBeenCalledTimes(1)
    const [url, opt] = fetch.mock.calls[0]
    expect(url).toBe('/api/resumes/r')
    expect(opt).toMatchObject({ method: 'PATCH', keepalive: true, credentials: 'include' })
    expect(opt.headers['X-Expected-Account']).toBe('acc')
    expect(JSON.parse(opt.body)).toEqual({ json_data: 'typed', template: 't' })
  })
  it('says so when it is too much for the browser to send, and keeps it owed', async () => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch)
    const send = vi.fn().mockResolvedValue()
    const s = createSaver({ send })
    s.save('r', { json_data: 'é'.repeat(40_000) })
    expect(s.unload(path)).toBe(false)
    expect(fetch).not.toHaveBeenCalled()
    await tick(500)
    expect(send).toHaveBeenCalledTimes(1)
  })
  it('does nothing with nothing owed, or in a tab that shows another account', () => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch)
    const s = createSaver({ send: vi.fn() })
    expect(s.unload(path)).toBe(true)
    s.save('r', { a: 1 }); bindPageAccount('a'); markAccountChanged({ id: 'b' })
    expect(s.unload(path)).toBe(true)
    expect(fetch).not.toHaveBeenCalled()
  })
})
