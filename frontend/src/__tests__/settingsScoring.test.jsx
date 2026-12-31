// Settings › the scoring context rows, and the notice about a prompt that lets the model make things up.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, cleanup, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'

vi.mock('../api', () => ({
  default: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() },
  authFailure: () => null,
}))
globalThis.__APP_VERSION__ = 'test'
const api = (await import('../api')).default
const { default: Settings } = await import('../screens/Settings')

const OWNER = { id: 'o1', name: 'Jordan', color: '#2f6fed', role: 'owner', has_pin: false }
const mount = async (settings = {}, invites = false) => {
  api.get.mockImplementation((path) => Promise.resolve({ data: {
    '/auth/me': { account: OWNER, accounts_count: 1, owner_has_pin: false },
    '/accounts': { accounts: [{ ...OWNER, is_self: true }], max_accounts: 5, self_id: 'o1' },
    '/resumes': [], '/cover-letters/templates': [], '/resumes/templates': [],
    '/settings': { cover_letter_voice_presets: [], autofill_field_patterns: {}, autofill_option_synonyms: {}, cv_tailor_prompt: 'my own prompt', persona_tailor_prompt: 'x', ...settings },
    '/settings/defaults': { cv_tailor_prompt: 'the default prompt' },
    '/resumes/tailor-prompt-status': { prompts: [{ key: 'cv_tailor_prompt', customised: true, invites_invention: invites }, { key: 'persona_tailor_prompt', customised: false, invites_invention: false }] },
  }[path] ?? {} }))
  api.patch.mockResolvedValue({ data: {} })
  render(<MemoryRouter initialEntries={['/settings']}><Settings /></MemoryRouter>)
  await waitFor(() => screen.getByText('Scoring behavior', { selector: 'div' }))
}
beforeEach(() => { vi.clearAllMocks() })
afterEach(() => cleanup())

describe('Settings › scoring', () => {
  it('the Persona facts are on unless turned off', async () => {
    await mount()
    const sw = screen.getByRole('switch', { name: 'Send Persona facts with each score' })
    expect(sw.getAttribute('aria-checked')).toBe('true')
    fireEvent.click(sw)
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/settings', { scoring_candidate_context: 'false' }))
  })
  it('the limit of an automatic pass is saved as a number', async () => {
    await mount({ scoring_max_jobs_per_pass: 0 })
    const box = screen.getByLabelText('Jobs per automatic pass')
    expect(box.value).toBe('0')
    fireEvent.change(box, { target: { value: '25' } }); fireEvent.blur(box)
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/settings', { scoring_max_jobs_per_pass: '25' }))
  })
  it('one report per résumé says that it is one call each', async () => {
    await mount()
    fireEvent.click(screen.getByLabelText('Full report covers'))
    fireEvent.click(await screen.findByRole('option', { name: 'Every résumé: one call each' }))
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/settings', { scoring_full_scope: 'each' }))
  })
  it('the other requisition choice saves its key', async () => {
    await mount()
    fireEvent.click(screen.getByLabelText('Same text, another requisition number'))
    fireEvent.click(await screen.findByRole('option', { name: 'Treat it as a copy' }))
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/settings', { dedup_distinct_requisitions: 'follow' }))
  })
})

describe('Settings › the tailoring prompt notice', () => {
  it('stays away while the prompts are fine', async () => {
    await mount()
    await waitFor(() => expect(api.get).toHaveBeenCalledWith('/resumes/tailor-prompt-status'))
    expect(document.querySelector('[data-prompt-notice]')).toBeNull()
  })
  it('changes nothing until the reset is confirmed', async () => {
    await mount({}, true)
    fireEvent.click(await screen.findByRole('button', { name: 'Review and reset Résumé tailoring prompt' }))
    expect(screen.getByLabelText('Résumé tailoring prompt', { selector: 'textarea' }).value).toBe('my own prompt')
    fireEvent.click(screen.getByRole('button', { name: 'Reset Résumé tailoring prompt to default' }))
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(api.patch).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Reset Résumé tailoring prompt to default' }))
    fireEvent.click(screen.getByRole('button', { name: 'Reset to default' }))
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/settings', { cv_tailor_prompt: 'the default prompt' }), { timeout: 2000 })
  })
})
