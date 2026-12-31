// A save that fails late must not undo a newer one: Persona's save on leaving, the Settings
// lists, whose editor opens with what the screen believes is stored, and the two document
// editors, where something else may have replaced the text meanwhile.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, act, cleanup, waitFor } from '@testing-library/react'
import { MemoryRouter, Routes, Route, useNavigate } from 'react-router-dom'

vi.mock('../api', () => ({
  default: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() },
  accountChanged: () => null, writeHeaders: () => ({}), authFailure: () => null,
}))
globalThis.__APP_VERSION__ = 'test'
const api = (await import('../api')).default
const { default: Persona } = await import('../screens/Persona')
const { default: Settings } = await import('../screens/Settings')
const { default: CoverLetterEditor } = await import('../screens/CoverLetterEditor')
const { default: ResumeEditor } = await import('../screens/ResumeEditor')
const { _resetSaveQueues } = await import('../autosave')

const wait = (ms = 0) => act(() => new Promise((r) => setTimeout(r, ms)))
const late = () => { let fail; const answer = new Promise((_, no) => { fail = () => no(new TypeError('Failed to fetch')) }); return { answer, fail } }
beforeEach(() => { vi.clearAllMocks(); _resetSaveQueues() })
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

describe('a regenerated cover letter', () => {
  const FIRST = { greeting: 'Dear team,', body_paragraphs: ['One'] }, NEW = { greeting: 'REGENERATED', body_paragraphs: ['New'] }
  let stored, live, run
  const regenerate = async () => {
    fireEvent.click(screen.getByText(/^Regenerate…/)); await wait(20)
    fireEvent.click(screen.getAllByRole('button', { name: /Regenerate/ }).at(-1))
    await waitFor(() => expect(api.post).toHaveBeenCalled())
  }
  const failedEdit = async () => {
    render(<MemoryRouter initialEntries={['/cover-letters/cl1']}><Routes><Route path="/cover-letters/:id" element={<CoverLetterEditor />} /></Routes></MemoryRouter>)
    fireEvent.change(await screen.findByDisplayValue('Dear team,'), { target: { value: 'Old edit' } })
    await screen.findAllByText(/last edit is not stored/)
  }
  beforeEach(() => {
    stored = { id: 'cl1', name: 'L', resume_id: 'r1', job_id: 'j1', template: 'inter', page_format: 'letter', json_data: FIRST }
    live = []; run = { status: 'completed' }
    globalThis.URL.createObjectURL = () => 'blob:x'; globalThis.URL.revokeObjectURL = () => {}
    api.get.mockImplementation(async (url) => ({ data: {
      '/cover-letters/cl1': stored, '/cover-letters/cl1/pdf': new ArrayBuffer(0), '/resumes': [{ id: 'r1', name: 'Base' }], '/persona': {}, '/settings': {},
      '/cover-letters/templates': [{ id: 'inter', name: 'Inter' }, { id: 'plain', name: 'Plain' }], '/monitor/active': live, '/monitor/run/g1': run,
    }[url] ?? [] }))
    api.patch.mockReset().mockImplementation(async (u, b) => { stored = { ...stored, ...b }; return { data: {} } })
    api.patch.mockRejectedValueOnce(new Error('offline'))
    api.post.mockImplementation(async () => { stored = { ...stored, json_data: NEW }; return { data: { run_id: 'g1' } } })
  })
  it('is not replaced by an older edit that failed, on leaving the screen', async () => {
    await failedEdit(); await regenerate()
    await screen.findByDisplayValue('REGENERATED', {}, { timeout: 4000 })
    const says = screen.queryByTitle(/last edit is not stored/)
    cleanup(); await wait(20)
    expect(stored.json_data).toEqual(NEW)
    expect(says).toBeNull()
  }, 10000)
  it('nor when a template is picked afterwards', async () => {
    await failedEdit(); await regenerate()
    await screen.findByDisplayValue('REGENERATED', {}, { timeout: 4000 })
    fireEvent.click(screen.getByTitle('Cover letter template')); fireEvent.click(await screen.findByRole('option', { name: 'Plain' }))
    cleanup(); await wait(20)
    expect(stored).toMatchObject({ template: 'plain', json_data: NEW })
  }, 10000)
  it('nor when the screen is left while the run is still on its way', async () => {
    live = [{ job_type: 'generate_cover_letter', scope_key: 'cl:cl1', run_id: 'g1' }]
    await api.patch().catch(() => {})   // this edit could be stored
    render(<MemoryRouter initialEntries={['/cover-letters/cl1']}><Routes><Route path="/cover-letters/:id" element={<CoverLetterEditor />} /></Routes></MemoryRouter>)
    await screen.findByDisplayValue('Dear team,'); await wait(20)
    fireEvent.change(screen.getByLabelText('Greeting'), { target: { value: 'Typed over the run' } })
    stored = { ...stored, json_data: NEW }   // the run has ended, and the screen does not know yet
    cleanup(); await wait(20)
    expect(stored.json_data).toEqual(NEW)
  }, 10000)
  it('gives the edit back when the run fails', async () => {
    api.post.mockImplementation(async () => ({ data: { run_id: 'g1' } }))
    run = { status: 'failed', error: 'no answer' }
    await failedEdit(); await regenerate()
    await waitFor(() => expect(stored.json_data.greeting).toBe('Old edit'), { timeout: 5000 })
    expect(screen.getByLabelText('Greeting').value).toBe('Old edit')
  }, 10000)
})

describe('the résumé editor', () => {
  const summary = () => screen.findByDisplayValue(/^(First|Old edit|Put back|Second)/)
  const doc = (id, text) => ({ id, name: id, is_base: true, template: 'inter', page_format: 'letter', json_data: { header: { name: 'Sam', contact_items: [{ text: 'Lisbon' }, { text: 'Porto' }] }, summary: text, experience: [], skills: {} } })
  let stored, go
  beforeEach(() => {
    localStorage.setItem('jobnavigator_v2_resume_sections', JSON.stringify(['Header', 'Summary']))
    stored = { a: doc('a', 'First'), b: doc('b', 'Second') }
    globalThis.URL.createObjectURL = () => 'blob:x'; globalThis.URL.revokeObjectURL = () => {}
    api.get.mockImplementation(async (url) => ({ headers: {}, data: {
      '/resumes/a': stored.a, '/resumes/b': stored.b, '/resumes/a/pdf': new ArrayBuffer(0), '/resumes/b/pdf': new ArrayBuffer(0), '/settings': {},
      '/resumes/templates': [{ id: 'inter', name: 'Inter' }, { id: 'plain', name: 'Plain' }], '/resumes/a/versions': [{ id: 'v1', reason: 'edit', template: 'inter', created_at: '2026-01-01T00:00:00Z' }],
    }[url] ?? [] }))
    api.patch.mockReset().mockImplementation(async (u, b) => { const id = u.split('/').pop(); stored[id] = { ...stored[id], ...b }; return { data: {} } })
    api.post.mockImplementation(async () => { stored.a = doc('a', 'Put back'); return { data: stored.a } })
  })
  const Go = () => { go = useNavigate(); return null }
  const open = () => {
    render(<MemoryRouter initialEntries={['/resumes/a']}><Go /><Routes><Route path="/resumes/:id" element={<ResumeEditor />} /></Routes></MemoryRouter>)
    return summary()
  }
  it('opened again after a failed save, shows the edit that it still owes', async () => {
    api.patch.mockRejectedValueOnce(new Error('offline'))
    fireEvent.change(await open(), { target: { value: 'Old edit' } })
    await screen.findAllByText(/last edit is not stored/)
    act(() => go('/resumes/b')); await screen.findByDisplayValue('Second')
    act(() => go('/resumes/a'))
    expect(await screen.findByDisplayValue('Old edit')).toBeTruthy()
    fireEvent.click(await screen.findByTitle('Résumé template')); fireEvent.click(await screen.findByRole('option', { name: 'Plain' }))
    cleanup(); await wait(20)
    expect(stored.a).toMatchObject({ template: 'plain', json_data: { summary: 'Old edit' } })
  })
  it('takes no Undo for a text that an earlier version has replaced', async () => {
    await open()
    fireEvent.click(screen.getByTitle('Remove contact item 2'))
    const undo = await screen.findByText('Undo')
    fireEvent.click(screen.getByTitle('More')); fireEvent.click(await screen.findByText(/Earlier versions/))
    fireEvent.click(await screen.findByText('Put back'))
    await screen.findByDisplayValue('Put back')
    if (undo.isConnected) fireEvent.click(undo)
    cleanup(); await wait(20)
    expect(stored.a.json_data).toEqual(doc('a', 'Put back').json_data)
  })
})
