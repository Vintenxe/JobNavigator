import React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'

vi.mock('../api', () => ({ default: { get: vi.fn(), post: vi.fn() }, authFailure: () => null }))
import api from '../api'
import ConfigPanel, { ImportModal, SummaryModal } from '../screens/ConfigPanel'
import { searchRows, settingRows, shownValue } from '../screens/configLabels'

const PREVIEW = {
  dry_run: true, created: [], updated: [], warnings: [],
  searches: [
    { index: 0, name: 'Core', status: 'changed', new_name: 'Core (imported)', changes: [{ field: 'hours_old', old: 24, new: 72 }], values: {}, warnings: [], errors: [] },
    { index: 1, name: 'Fresh', status: 'added', new_name: 'Fresh', changes: [], values: { search_term: 'sre' }, warnings: [], errors: [] },
    { index: 2, name: 'Same', status: 'same', new_name: null, changes: [], values: {}, warnings: [], errors: [] },
    { index: 3, name: 'Broken', status: 'invalid', new_name: null, changes: [], values: {}, warnings: [], errors: ['The search has no term'] }],
  settings: [
    { key: 'scrape_interval_minutes', status: 'changed', old: 60, new: 180, editable: true, error: null },
    { key: 'backup_cron', status: 'changed', old: '0 3 * * *', new: '', editable: false, error: 'Managed by the account owner' },
    { key: 'digest_cron', status: 'same', old: '', new: '', editable: true, error: null }],
}
beforeEach(() => vi.clearAllMocks())

describe('values as a person reads them', () => {
  it('schedules, switches, lists and terms', () => {
    expect(shownValue('scrape_interval_minutes', 180)).toBe('Every 3 hours')
    expect(shownValue('scrape_interval_minutes', 0)).toBe('Off')
    expect(shownValue('run_interval_minutes', 1440)).toBe('Every day')
    expect(shownValue('backup_cron', '0 3 * * *')).toBe('daily at 03:00 UTC')
    expect(shownValue('backup_cron', '')).toBe('Off')
    expect(shownValue('hours_old', 72)).toBe('3 days')
    expect(shownValue('is_remote', null)).toBe('Any')
    expect(shownValue('title_exclude_global', [])).toBe('Not set')
    expect(shownValue('search_terms', [{ term: 'a, b', enabled: true }, { term: 'c', enabled: false }])).toBe('a, b · c (off)')
    expect(shownValue('prompt_caching_enabled', true)).toBe('On')
  })
  it('a group shows its terms once', () => {
    const labels = searchRows({ search_mode: 'keyword', search_term: 'a', search_terms: [{ term: 'a', enabled: true }], job_type: 'fulltime', job_types: ['fulltime'], max_pages: 50 }).map(([l]) => l)
    expect(labels).toEqual(['Type', 'Search terms', 'Employment types'])
  })
  it('settings come grouped, without empty groups', () => {
    expect(settingRows([{ key: 'scoring_default_depth', value: 'full' }])).toEqual([['Scoring and writing', [['Scoring depth', 'Full']]]])
  })
})

describe('import', () => {
  it('starts with nothing picked and offers only what can be taken', () => {
    render(<ImportModal plan={{ file: 'c.json', document: {}, preview: PREVIEW }} onClose={vi.fn()} onImported={vi.fn()} />)
    expect(screen.getAllByRole('checkbox').map((c) => [c.getAttribute('aria-label'), c.getAttribute('aria-checked')])).toEqual([
      ['Import Core', 'false'], ['Import Fresh', 'false'], ['Import Company and search runs', 'false']])
    expect(screen.getByRole('button', { name: 'Import' }).disabled).toBe(true)
    expect(screen.getByText('The search has no term')).toBeTruthy()
    expect(screen.getByText('Managed by the account owner')).toBeTruthy()
    expect(screen.getByText(/This one is added as “Core \(imported\)”/)).toBeTruthy()
  })
  it('sends exactly the picked ones', async () => {
    const document = { format: 'x' }, onImported = vi.fn(), out = { created: [{}], updated: [] }
    api.post.mockResolvedValue({ data: out })
    render(<ImportModal plan={{ file: 'c.json', document, preview: PREVIEW }} onClose={vi.fn()} onImported={onImported} />)
    fireEvent.click(screen.getByLabelText('Import Fresh')); fireEvent.click(screen.getByLabelText('Import Company and search runs'))
    fireEvent.click(screen.getByRole('button', { name: 'Import 1 search and 1 setting' }))
    await waitFor(() => expect(onImported).toHaveBeenCalledWith(out))
    expect(api.post).toHaveBeenCalledWith('/config/import', { document, dry_run: false, apply: { searches: [1], settings: ['scrape_interval_minutes'] } })
  })
  it('a refusal stays in the dialog', async () => {
    api.post.mockRejectedValue({ response: { status: 422, data: { detail: 'Too old' } } })
    render(<ImportModal plan={{ file: 'c.json', document: {}, preview: PREVIEW }} onClose={vi.fn()} onImported={vi.fn()} />)
    fireEvent.click(screen.getByLabelText('Select all: Searches · 4'))
    fireEvent.click(screen.getByRole('button', { name: 'Import 2 searches' }))
    expect((await screen.findByRole('alert')).textContent).toBe('Too old Nothing was imported.')
  })
  it('a file that is not JSON is refused before anything is sent', async () => {
    const { container } = render(<ConfigPanel push={vi.fn()} />)
    fireEvent.change(container.querySelector('[data-config-file]'), { target: { files: [new File(['nope'], 'bad.json')] } })
    expect(await screen.findByText(/bad.json is not a configuration file/)).toBeTruthy()
    expect(api.post).not.toHaveBeenCalled()
  })
})

it('the summary has a page of its own for the printer, gone with the dialog', () => {
  const doc = { exported_at: '2027-01-01T00:00:00Z', searches: [{ name: 'Core', active: false, search_mode: 'keyword', search_term: 'sre' }], settings: [{ key: 'scoring_default_depth', value: 'light' }] }
  const { unmount } = render(<SummaryModal doc={doc} onClose={vi.fn()} />)
  expect(document.querySelector('.jn-print').textContent).toContain('Core (paused)')
  unmount()
  expect(document.querySelector('.jn-print')).toBeNull()
})

it('shows the options of a USAJOBS search in words', () => {
  const rows = Object.fromEntries(searchRows({ name: 'Federal', search_mode: 'usajobs', search_term: 'network',
    source_options: { series: ['2210'], clearances: ['3'], posted_within_days: 7 } }))
  expect(rows['USAJOBS options']).toBe('series 2210 · clearance: Top Secret · last 7 days')
  expect(Object.keys(Object.fromEntries(searchRows({ name: 'x', source_options: null })))).not.toContain('USAJOBS options')
})
