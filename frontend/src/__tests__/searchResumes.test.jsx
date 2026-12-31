// The résumés a search scores against: the same picker as a company's.
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { cleanup, render, screen, fireEvent, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import Searches from '../screens/Searches'
import { runCost } from '../screens/Stats'

vi.mock('../api', () => ({
  default: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() },
}))
const api = (await import('../api')).default

const SEARCH = { id: 's1', name: 'Net', search_mode: 'keyword', search_term: 'net', location: '', country: 'usa', active: true, sources: ['indeed'], auto_scoring_depth: 'light' }
const mount = async (search = {}, { resumes = [{ id: 'r1', name: 'Networks' }, { id: 'r2', name: 'Security' }], persona = { summary: 'x' } } = {}) => {
  api.get.mockImplementation((path) => Promise.resolve({ data: {
    '/searches': [{ ...SEARCH, ...search }], '/resumes': resumes, '/persona': { resume_content: persona }, '/health/entities': {},
  }[path] ?? [] }))
  api.post.mockResolvedValue({ data: {} }); api.patch.mockResolvedValue({ data: {} })
  render(<MemoryRouter><Searches /></MemoryRouter>)
  fireEvent.click(await screen.findByLabelText('More actions'))
}
const edit = async () => { fireEvent.click(await screen.findByText('Edit search')); return within(await screen.findByRole('group', { name: 'Score new jobs against' })) }
beforeEach(() => { vi.clearAllMocks(); sessionStorage.clear() })
afterEach(() => cleanup())

describe('résumés of a search', () => {
  it('nothing selected means the default; a pick is saved', async () => {
    await mount()
    const row = await edit()
    expect(row.getByText(/Nothing selected, so new jobs use your default résumé/)).toBeTruthy()
    fireEvent.click(row.getByText('Security')); fireEvent.click(row.getByText('Persona'))
    expect(row.getByText(/scored against Security, Persona\./)).toBeTruthy()
    fireEvent.click(screen.getByText('Save changes'))
    await waitFor(() => expect(api.patch).toHaveBeenCalled())
    expect(api.patch.mock.calls[0][1].selected_resume_ids).toEqual(['r2', 'persona'])
  })
  it('a stored pick is on, and can be taken off', async () => {
    await mount({ selected_resume_ids: ['r1'] })
    const row = await edit()
    expect(row.getByText('Networks').closest('[aria-pressed]').getAttribute('aria-pressed')).toBe('true')
    fireEvent.click(row.getByText('Networks'))
    fireEvent.click(screen.getByText('Save changes'))
    await waitFor(() => expect(api.patch).toHaveBeenCalled())
    expect(api.patch.mock.calls[0][1].selected_resume_ids).toEqual([])
  })
  it('a duplicate leaves a deleted résumé out', async () => {
    await mount({ selected_resume_ids: ['gone', 'r1', 'persona'] })
    await waitFor(() => expect(api.get).toHaveBeenCalledWith('/persona'))
    fireEvent.click(await screen.findByText('Duplicate'))
    await waitFor(() => expect(api.post).toHaveBeenCalled())
    expect(api.post.mock.calls[0][1].selected_resume_ids).toEqual(['r1', 'persona'])
  })
  it('without a résumé to pick the row is not there', async () => {
    await mount({}, { resumes: [], persona: {} })
    fireEvent.click(await screen.findByText('Edit search'))
    await screen.findByText('Save changes')
    expect(screen.queryByRole('group', { name: 'Score new jobs against' })).toBeNull()
  })
})

it('a run names its estimated cost and its calls', () => {
  expect(runCost({ calls: 14, cost_usd: 0.1234 })).toBe('about $0.12 · 14 calls')
  expect(runCost({ calls: 1, cost_usd: 0.0004 })).toBe('under $0.01 · 1 call')
  expect(runCost({ calls: 1200, cost_usd: 0 })).toBe('1,200 calls')
  expect(runCost(null)).toBe(''); expect(runCost({ calls: 0, cost_usd: 0 })).toBe('')
})
