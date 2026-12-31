// The USAJOBS search: its form fields become `source_options`, and a stored search reads back.
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import Searches from '../screens/Searches'
import { usajobsBits, usajobsDraft, usajobsError, usajobsPayload } from '../screens/usajobs'

vi.mock('../api', () => ({
  default: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() },
}))
const api = (await import('../api')).default

const OPTIONS = { series: ['2210', '1550'], hiring_paths: ['vet'], clearances: ['2', '3'], agencies: ['ZZ01'], pay_min: 90000, pay_max: 150000, posted_within_days: 7 }
const FED = { id: 'f1', name: 'Federal IT', search_mode: 'usajobs', search_term: 'network', location: 'Denver, Colorado', active: false, sources: [], results_wanted: 50, source_options: OPTIONS }

const mockApi = (searches) => {
  api.get.mockImplementation((path) => Promise.resolve({ data: path === '/searches' ? searches : path === '/health/entities' ? {} : [] }))
  api.post.mockResolvedValue({ status: 200, data: { ...FED, name: 'Fed', active: false } })
  api.patch.mockResolvedValue({ data: FED })
}
const renderScreen = () => render(<MemoryRouter><Searches /></MemoryRouter>)

describe('USAJOBS options', () => {
  it('a stored search survives the form unchanged', () => {
    expect(usajobsPayload(usajobsDraft(OPTIONS))).toEqual(OPTIONS)
  })
  it('reads typed codes and amounts, and sends nothing for an empty field', () => {
    expect(usajobsPayload({ ...usajobsDraft(null), series: ' 2210; 0854 ', pay_min: '90,000', posted_within_days: '400' })).toEqual({
      series: ['2210', '0854'], agencies: [], hiring_paths: [], clearances: [], pay_min: 90000, pay_max: null, posted_within_days: 60 })
  })
  it('says what it asks for, and never a guessed clearance name', () => {
    expect(usajobsBits(OPTIONS).join(' · ')).toBe(
      'series 2210, 1550 · agency ZZ01 · Veterans · clearance: Code 2, Top Secret · $90,000–$150,000 a year · last 7 days')
    expect(usajobsBits(null)).toEqual([])
  })
  it('needs a keyword, a series or an agency', () => {
    expect(usajobsError({ source_options: { pay_min: 1 } })).toMatch(/keyword, an occupational series or an agency/)
    expect(usajobsError({ source_options: { series: ['2210'] } })).toBeNull()
    expect(usajobsError({ search_term: 'x' })).toBeNull()
  })
})

describe('USAJOBS · Searches', () => {
  beforeEach(() => { vi.clearAllMocks(); sessionStorage.clear() })

  it('the card has the badge and the summary', async () => {
    mockApi([FED])
    renderScreen()
    expect((await screen.findByText('USAJOBS')).className).toContain('sm-usajobs')
    expect(screen.getByText(/“network” · Denver, Colorado · series 2210, 1550/)).toBeTruthy()
  })

  it('a new search sends its options and says it starts paused', async () => {
    mockApi([])
    renderScreen()
    fireEvent.click((await screen.findAllByText('+ New search'))[0])
    fireEvent.click(await screen.findByLabelText('Mode'))
    fireEvent.click(await screen.findByRole('option', { name: /USAJOBS/ }))
    expect(screen.getByText('Starts paused: save your key in Settings, run a Test, then resume it')).toBeTruthy()
    fireEvent.change(screen.getByPlaceholderText('e.g. TPM roles — Tier 1'), { target: { value: 'Fed' } })
    fireEvent.change(screen.getByLabelText('Occupational series'), { target: { value: '2210' } })
    const vets = screen.getByRole('button', { name: 'Veterans' })
    expect(vets.getAttribute('aria-pressed')).toBe('false')
    fireEvent.click(vets)
    expect(screen.getByRole('button', { name: 'Veterans' }).getAttribute('aria-pressed')).toBe('true')
    fireEvent.click(screen.getByText('Create search'))
    await waitFor(() => expect(api.post).toHaveBeenCalled())
    const [, payload] = api.post.mock.calls.find(([p]) => p === '/searches')
    expect(payload).toMatchObject({ search_mode: 'usajobs', location: '', sources: [], source_options: { series: ['2210'], hiring_paths: ['vet'], pay_min: null } })
    expect('active' in payload).toBe(false)
    expect(await screen.findByText(/“Fed” created paused\. Save your key in Settings/)).toBeTruthy()
  })

  it('other modes send no source options', async () => {
    mockApi([{ ...FED, search_mode: 'himalayas', name: 'Remote', source_options: null }])
    renderScreen()
    fireEvent.click(await screen.findByText('Remote'))
    fireEvent.click(await screen.findByText('Save changes'))
    await waitFor(() => expect(api.patch).toHaveBeenCalled())
    expect('source_options' in api.patch.mock.calls[0][1]).toBe(false)
  })
})
