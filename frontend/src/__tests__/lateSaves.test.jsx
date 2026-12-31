// A save that fails late must not undo a newer one: Persona's save on leaving, and the
// Settings lists, whose editor opens with what the screen believes is stored.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, act, cleanup, waitFor } from '@testing-library/react'
import { MemoryRouter, Routes, Route } from 'react-router-dom'

vi.mock('../api', () => ({
  default: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() },
  accountChanged: () => null, writeHeaders: () => ({}), authFailure: () => null,
}))
globalThis.__APP_VERSION__ = 'test'
const api = (await import('../api')).default
const { default: Persona } = await import('../screens/Persona')
const { default: Settings } = await import('../screens/Settings')
const { default: CoverLetterEditor } = await import('../screens/CoverLetterEditor')

const wait = (ms = 0) => act(() => new Promise((r) => setTimeout(r, ms)))
const late = () => { let fail; const answer = new Promise((_, no) => { fail = () => no(new TypeError('Failed to fetch')) }); return { answer, fail } }
beforeEach(() => vi.clearAllMocks())
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('Persona, left with an edit still to save', () => {
  const open = async () => { render(<MemoryRouter><Persona /></MemoryRouter>); return screen.findByDisplayValue('Sam') }
  const nameOf = (body) => body.contact?.first_name
  let kept
  beforeEach(() => {
    kept = late()
    vi.stubGlobal('fetch', vi.fn(() => kept.answer))
    api.get.mockImplementation(async (url) => ({ data: url === '/persona' ? { contact: { first_name: 'Sam' } } : [] }))
    api.patch.mockResolvedValue({ data: {} })
  })
  it('is not sent again once a newer edit was stored', async () => {
    fireEvent.change(await open(), { target: { value: 'Old' } })
    cleanup()
    expect(nameOf(JSON.parse(fetch.mock.calls[0][1].body))).toBe('Old')
    fireEvent.change(await open(), { target: { value: 'New' } })
    await waitFor(() => expect(api.patch).toHaveBeenCalledTimes(1), { timeout: 2000 })
    kept.fail(); await wait()
    expect(api.patch.mock.calls.map((c) => nameOf(c[1]))).toEqual(['New'])
  })
  it('goes as a plain request when the browser refuses it', async () => {
    fireEvent.change(await open(), { target: { value: 'Only' } })
    cleanup(); kept.fail(); await wait()
    expect(api.patch.mock.calls.map((c) => nameOf(c[1]))).toEqual(['Only'])
  })
})

describe('a Settings list', () => {
  it('shows what was stored after an older save failed behind it', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: false, json: async () => ({}) })))
    api.get.mockImplementation(async (url) => ({ data: {
      '/auth/me': { account: { id: 'o1', name: 'Jordan', role: 'owner' }, accounts_count: 1 },
      '/settings': { title_exclude_global: ['stored'], cover_letter_voice_presets: [], autofill_field_patterns: {}, autofill_option_synonyms: {} }, '/settings/defaults': {},
      '/resumes': [], '/cover-letters/templates': [], '/resumes/templates': [],
    }[url] ?? {} }))
    const first = late()
    api.patch.mockImplementationOnce(() => first.answer).mockResolvedValue({ data: {} })
    render(<MemoryRouter initialEntries={['/settings?tab=scraping']}><Settings /></MemoryRouter>)
    const editor = async () => { fireEvent.click(await screen.findByLabelText(/Title exclude/)); return screen.findByRole('textbox', { name: /Title exclude/ }) }
    const box = await editor()
    fireEvent.change(box, { target: { value: 'one' } }); await wait(650)
    fireEvent.change(box, { target: { value: 'one\ntwo' } }); await wait(650)
    expect(api.patch.mock.calls.map((c) => c[1].title_exclude_global)).toEqual([['one'], ['one', 'two']])
    first.fail(); await wait()
    fireEvent.keyDown(document, { key: 'Escape' })
    expect((await editor()).value).toBe('one\ntwo')
  })
})

describe('the cover letter editor', () => {
  const letter = { id: 'cl1', name: 'L', template: 'inter', page_format: 'letter', json_data: { greeting: 'Dear team,', body_paragraphs: ['One'] } }
  const open = async () => {
    render(<MemoryRouter initialEntries={['/cover-letters/cl1']}><Routes><Route path="/cover-letters/:id" element={<CoverLetterEditor />} /></Routes></MemoryRouter>)
    return screen.findByDisplayValue('Dear team,')
  }
  const saved = () => api.patch.mock.calls.filter(([u]) => u === '/cover-letters/cl1').map(([, b]) => b)
  beforeEach(() => {
    api.get.mockImplementation(async (url) => ({ data: url === '/cover-letters/cl1' ? letter : url.endsWith('/pdf') ? new ArrayBuffer(0) : url === '/persona' || url === '/settings' ? {} : [] }))
    api.patch.mockResolvedValue({ data: {} })
  })
  it('sends an edit made just before leaving the screen', async () => {
    fireEvent.change(await open(), { target: { value: 'Dear Sam,' } })
    cleanup(); await wait()
    expect(saved().map((b) => b.json_data.greeting)).toEqual(['Dear Sam,'])
  })
  it('sends a failed edit again with the next one', async () => {
    api.patch.mockRejectedValueOnce(new Error('offline'))
    const box = await open()
    fireEvent.change(box, { target: { value: 'Dear Sam,' } })
    await screen.findAllByText(/last edit is not stored/)
    cleanup(); await wait()
    expect(saved().map((b) => b.json_data.greeting)).toEqual(['Dear Sam,', 'Dear Sam,'])
  })
})
