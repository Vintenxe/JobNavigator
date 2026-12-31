// The cover letter editor's list of what to check before sending: it follows the text, a checked row goes
// for good, and the letter itself is only changed by the user.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, act, cleanup, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import { openClaims } from '../letterClaims'

vi.mock('../api', () => ({
  default: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() },
  accountChanged: () => null, writeHeaders: () => ({}), authFailure: () => null,
}))
globalThis.__APP_VERSION__ = 'test'
const api = (await import('../api')).default
const { default: CoverLetterEditor } = await import('../screens/CoverLetterEditor')
const { _resetSaveQueues } = await import('../autosave')

const BODY = ['I built Kafka pipelines. I led a team of 12.', 'I’m at **Acme** now.']
const claim = (text, n = 1, reason = `${text} is not in the résumé or your notes`) => ({ text, where: `Paragraph ${n}`, reason })
const shown = (body_paragraphs, ...claims) => openClaims({ body_paragraphs, _claims: claims }).flatMap((row) => row.claims.map((c) => c.text))

describe('openClaims', () => {
  it('shows a claim in its sentence, and the claims of one sentence together', () => {
    const reason = (t) => `${t} is not in the résumé or your notes`
    expect(openClaims({ body_paragraphs: BODY, _claims: [claim('12'), claim('Kafka'), claim('led a team')] })).toEqual([
      { paragraph: 1, text: 'I built Kafka pipelines.', claims: [{ index: 1, at: 8, text: 'Kafka', reason: reason('Kafka') }] },
      { paragraph: 1, text: 'I led a team of 12.', claims: [{ index: 2, at: 2, text: 'led a team', reason: reason('led a team') }, { index: 0, at: 16, text: '12', reason: reason('12') }] },
    ])
  })
  it('is closed when the text no longer has it', () => {
    expect(shown(['I built pipelines.'], claim('Kafka'))).toEqual([])
    expect(shown(['A team of 120, 12.5 of them new, and 1,12'], claim('12'))).toEqual([])
    expect(shown(['Kafkaesque'], claim('Kafka'))).toEqual([])
  })
  it('follows a claim to another paragraph, whatever its quotes, case and bold', () => {
    expect(openClaims({ body_paragraphs: ['x', 'KAFKA it is'], _claims: [claim('Kafka')] })[0]).toMatchObject({ paragraph: 2, claims: [{ text: 'KAFKA' }] })
    expect(shown(BODY, claim("I'm at Acme", 2))).toEqual(["I'm at Acme"])
    expect(shown(['C++ (and $5M?)'], claim('C++'), claim('$5M'))).toEqual(['C++', '$5M'])
  })
  it('reads a letter without a list, and an odd one', () => {
    for (const d of [null, {}, { body_paragraphs: BODY }, { body_paragraphs: 'x', _claims: [claim('x')] }, { body_paragraphs: BODY, _claims: 'x' },
      { body_paragraphs: [null, 5], _claims: [null, {}, { text: 7 }, claim('5')] }]) expect(openClaims(d)).toEqual([])
  })
})

describe('the notice in the editor', () => {
  const TITLE = 'Check these before you send it'
  let stored
  const open = async (json_data) => {
    stored = { id: 'cl1', name: 'L', resume_id: 'r1', job_id: 'j1', template: 'inter', page_format: 'letter', json_data }
    render(<MemoryRouter initialEntries={['/cover-letters/cl1']}><Routes><Route path="/cover-letters/:id" element={<CoverLetterEditor />} /></Routes></MemoryRouter>)
    await screen.findByLabelText('Greeting')
  }
  const notice = () => screen.queryByRole('region', { name: TITLE })
  const letter = (...claims) => ({ greeting: 'Dear team,', body_paragraphs: BODY, _claims: claims })
  beforeEach(() => {
    vi.clearAllMocks(); _resetSaveQueues(); localStorage.clear()
    globalThis.URL.createObjectURL = () => 'blob:x'; globalThis.URL.revokeObjectURL = () => {}
    api.get.mockImplementation(async (url) => ({ data: {
      '/cover-letters/cl1': stored, '/cover-letters/cl1/pdf': new ArrayBuffer(0), '/resumes': [{ id: 'r1', name: 'Base' }], '/persona': {}, '/settings': {},
      '/monitor/run/g1': { status: 'completed' },
    }[url] ?? [] }))
    api.post.mockImplementation(async () => ({ data: {} }))   // the check that the posting is still open
    api.patch.mockImplementation(async (u, b) => { stored = { ...stored, ...b }; return { data: {} } })
  })
  afterEach(cleanup)

  it('is not there for a letter without claims', async () => {
    await open({ greeting: 'Dear team,', body_paragraphs: BODY })
    expect(notice()).toBeNull()
  })
  it('lists each claim, and a checked one goes for good, with an undo', async () => {
    await open(letter(claim('Kafka'), claim('12')))
    const rows = () => within(notice()).getAllByRole('listitem').map((r) => r.textContent)
    expect(rows()).toHaveLength(2)
    expect(notice().textContent).toContain('I built Kafka pipelines.')
    expect([...notice().querySelectorAll('strong')].map((m) => m.textContent)).toEqual(['Kafka', '12'])
    expect(rows()[0]).toContain('Kafka is not in the résumé or your notes.')
    fireEvent.click(screen.getByRole('button', { name: 'Checked: Kafka' }))
    expect(rows()).toHaveLength(1)
    await waitFor(() => expect(stored.json_data._claims).toEqual([claim('12')]), { timeout: 3000 })
    expect(stored.json_data.body_paragraphs).toEqual(BODY)
    fireEvent.click(await screen.findByText('Undo'))
    expect(rows()).toHaveLength(2)
    fireEvent.click(screen.getByRole('button', { name: 'Checked: Kafka' })); fireEvent.click(screen.getByRole('button', { name: 'Checked: 12' }))
    expect(notice()).toBeNull()
  })
  it('goes when the text no longer has the claim, and is back with it', async () => {
    await open(letter(claim('Kafka')))
    const box = screen.getByDisplayValue(BODY[0])
    fireEvent.change(box, { target: { value: 'I built pipelines.' } })
    expect(notice()).toBeNull()
    fireEvent.change(box, { target: { value: 'I built more Kafka pipelines.' } })
    expect(notice()).toBeTruthy()
  })
  it('has the list of the new letter after Regenerate', async () => {
    await open(letter(claim('Kafka')))
    api.post.mockImplementation(async (url) => { if (url === '/cover-letters/generate') stored = { ...stored, json_data: { greeting: 'NEW', body_paragraphs: ['I know Scala.'], _claims: [claim('Scala')] } }; return { data: { run_id: 'g1' } } })
    fireEvent.click(screen.getByText(/^Regenerate…/)); await act(() => new Promise((r) => setTimeout(r, 20)))
    fireEvent.click(screen.getAllByRole('button', { name: /Regenerate/ }).at(-1))
    await screen.findByDisplayValue('NEW', {}, { timeout: 4000 })
    expect(within(notice()).getAllByRole('button').map((b) => b.getAttribute('aria-label'))).toEqual(['Checked: Scala'])
  }, 10000)
})
