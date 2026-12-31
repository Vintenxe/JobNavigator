// Companies: import with a preview, export, and what a Test says per address.
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import Companies from '../screens/Companies'

vi.mock('../api', () => ({
  default: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() },
  bindPageAccount: () => {}, getPageAccount: () => null, markAccountChanged: () => {},
  beginOwnSwitch: () => {}, waitForWrites: () => Promise.resolve(),
}))
const api = (await import('../api')).default

const DOC = { format: 'jobnavigator-companies', version: 1, companies: [{ name: 'New Co' }, { name: 'Acme' }, { name: 'Bad' }] }
const REPLY = { dry_run: true, created: 0, counts: { add: 1, skip: 1, invalid: 1 }, companies: [
  { name: 'New Co', action: 'add', reason: null, scrape_urls: ['https://boards.greenhouse.io/newco'] },
  { name: 'Acme', action: 'skip', reason: 'You have this company already', scrape_urls: [] },
  { name: 'Bad', action: 'invalid', reason: 'http://10.0.0.1: The address points to a private or local network', scrape_urls: [] }] }
const ACME = { id: 'c1', name: 'Acme', active: true, tier: 1, scrape_urls: ['https://boards.greenhouse.io/acme'], aliases: [], selected_resume_ids: [], title_exclude_keywords: [], detected_scrape_types: {} }

beforeEach(() => {
  vi.clearAllMocks(); localStorage.clear()
  api.get.mockImplementation((path) => Promise.resolve({ data: path === '/companies' ? [ACME] : path === '/companies/export' ? DOC : path === '/persona' || path.startsWith('/auth') || path === '/health/entities' ? {} : [] }))
})
const renderScreen = () => render(<MemoryRouter><Companies /></MemoryRouter>)
const pickFile = async (text) => {
  fireEvent.click(await screen.findByText('Import / export'))
  expect(screen.getByRole('menuitem', { name: /Import from a file/ })).toBeTruthy()
  fireEvent.click(screen.getByRole('menuitem', { name: /Import from a file/ }))
  const file = new File([text], 'companies.json', { type: 'application/json' })
  file.text = () => Promise.resolve(text)
  fireEvent.change(screen.getByLabelText('Company list file'), { target: { files: [file] } })
}

describe('Company import and export', () => {
  it('previews the file and adds only after the confirmation', async () => {
    api.post.mockResolvedValueOnce({ data: REPLY }).mockResolvedValueOnce({ data: { ...REPLY, dry_run: false, created: 1 } })
    renderScreen()
    await pickFile(JSON.stringify(DOC))
    const dialog = await screen.findByRole('dialog', { name: 'Import companies' })
    expect(api.post).toHaveBeenCalledTimes(1)
    expect(api.post).toHaveBeenCalledWith('/companies/import', { document: DOC, dry_run: true })
    expect(within(dialog).getByText(/1 to add · 1 skipped · 1 not usable/)).toBeTruthy()
    for (const t of ['Will be added', 'Skipped', 'Not usable', 'You have this company already', /private or local network/]) expect(within(dialog).getByText(t)).toBeTruthy()
    fireEvent.click(within(dialog).getByText('Add 1 company'))
    await waitFor(() => expect(api.post).toHaveBeenLastCalledWith('/companies/import', { document: DOC, dry_run: false }))
    expect(await screen.findByText(/1 company added, inactive/)).toBeTruthy()
    expect(screen.queryByRole('dialog', { name: 'Import companies' })).toBeNull()
  })

  it('says why a file cannot be read, and adds nothing', async () => {
    renderScreen()
    await pickFile('not json')
    expect(await screen.findByText(/not a company list/)).toBeTruthy()
    expect(api.post).not.toHaveBeenCalled()
  })

  it('exports the tiers the list is filtered to', async () => {
    localStorage.setItem('company_filter_tiers', '["1"]')
    globalThis.URL.createObjectURL = vi.fn(() => 'blob:x'); globalThis.URL.revokeObjectURL = vi.fn()
    renderScreen()
    fireEvent.click(await screen.findByText('Import / export'))
    fireEvent.click(screen.getByRole('menuitem', { name: /Export to a file/ }))
    expect(await screen.findByText(/3 companies exported/)).toBeTruthy()
    expect(api.get).toHaveBeenCalledWith('/companies/export', { params: { tiers: '1' } })
  })
})

describe('Company Test, per address', () => {
  it('shows what each address gave and why one failed', async () => {
    api.post.mockResolvedValue({ data: { company: 'Acme', jobs: [], total_found: 3, urls_scraped: ['x'], url_results: [
      { url: 'https://boards.greenhouse.io/acme', ats: 'Greenhouse API', found: 3, rejected: 1, error: null },
      { url: 'POST|https://me:pw@careers.acme.com/widgets|{"a":1}', ats: 'Phenom API', found: 0, rejected: 0, error: 'The site answered HTTP 404' }] } })
    renderScreen()
    fireEvent.click(await screen.findByText('Test'))
    const list = await screen.findByRole('list', { name: 'Result of each address' })
    const [ok, bad] = within(list).getAllByRole('listitem')
    expect(ok.textContent).toContain('3 found') ; expect(ok.textContent).toContain('1 not a job link')
    expect(bad.textContent).toContain('Failed') ; expect(bad.textContent).toContain('The site answered HTTP 404')
    expect(bad.textContent).toContain('https://careers.acme.com/widgets') ; expect(bad.textContent).not.toContain('pw')
  })
})
