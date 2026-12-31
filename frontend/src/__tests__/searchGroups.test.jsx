// Searches screen, searches with several terms: what is sent, what stays as it was, the
// examples, the last run by term, Stop, the group Test and pausing several searches together.
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within, act } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import Searches from '../screens/Searches'

vi.mock('../api', () => ({
  default: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() },
}))
const api = (await import('../api')).default

const on = (...t) => t.map((term) => ({ term, enabled: true }))
const ONE = {
  id: 's1', name: 'One term', search_mode: 'keyword', search_term: 'a, b OR "c, d"', job_type: 'fulltime', location: '',
  country: 'usa', active: true, sources: ['indeed'], search_terms: null, job_types: null, cooldowns: [], last_query_breakdown: null,
}
const GROUP = {
  ...ONE, id: 's2', name: 'Group', search_term: 'net eng', search_terms: [...on('net eng'), { term: 'x, y', enabled: false }, ...on('cloud')],
  job_types: ['fulltime', 'contract'], group_budget: 80, category: 'Core', priority: 3, sources: ['linkedin', 'indeed'],
}
const BREAKDOWN = {
  totals: { terms: 2, queries: 2, requested: 200, fetched: 9, unique: 7, new: 4, known: 1, duplicate: 2, filtered: 1, over_budget: 1, failed: 1 },
  queries: [
    { term: 'net eng', job_type: null, source: 'linkedin', status: 'failed', fetched: 0, new: 0, error: '429' },
    { term: 'net eng', job_type: 'fulltime', source: 'indeed', status: 'ok', fetched: 9, new: 4, error: null },
    { term: 'cloud', job_type: null, source: 'linkedin', status: 'cooldown', fetched: 0, new: 0, error: 'waiting until 2027-01-01 14:00 UTC after HTTP 429' },
    { term: 'cloud', job_type: 'fulltime', source: 'indeed', status: 'empty', fetched: 0, new: 0, error: null },
  ],
  notes: ['LinkedIn does not filter by every employment type chosen here'],
}
const PLAN = { terms: 1, queries: 1, requests: 4, notes: ['Boards differ'], new_jobs_limit: 500 }

let active = []
const mockApi = (searches) => {
  active = []
  api.get.mockImplementation((path) => {
    if (path === '/searches') return Promise.resolve({ data: searches })
    if (path === '/searches/query-plan') return Promise.resolve({ data: PLAN })
    if (path === '/monitor/active') return Promise.resolve({ data: active })
    return Promise.resolve({ data: path === '/health/entities' ? {} : [] })
  })
  api.post.mockResolvedValue({ status: 200, data: {} })
  api.patch.mockResolvedValue({ data: {} })
}
const renderScreen = () => render(<MemoryRouter><Searches /></MemoryRouter>)
const box = () => screen.getByLabelText('Search terms')
const items = () => screen.queryAllByRole('listitem').map((el) => within(el).getByLabelText(/^Change /).textContent)
const openNew = async () => { fireEvent.click((await screen.findAllByText('+ New search'))[0]); await waitFor(box) }
const edit = async (name) => { fireEvent.click(await screen.findByText(name)); await screen.findByText('Save changes') }
const saved = async () => { fireEvent.click(screen.getByText('Save changes')); await waitFor(() => expect(api.patch).toHaveBeenCalled()); return api.patch.mock.calls[0][1] }
const created = async () => { fireEvent.click(screen.getByText('Create search')); await waitFor(() => expect(api.post).toHaveBeenCalled()); return api.post.mock.calls[0][1] }

beforeEach(() => { vi.clearAllMocks(); sessionStorage.clear() })

describe('terms editor', () => {
  it('adds by Enter and comma, keeps a quoted comma and says what was there already', async () => {
    mockApi([]); renderScreen(); await openNew()
    fireEvent.change(box(), { target: { value: 'net eng,' } })
    expect(items()).toEqual(['net eng'])
    fireEvent.change(box(), { target: { value: '"x,' } })
    expect(box().value).toBe('"x,')                          // inside a quote: not the end of the term
    fireEvent.change(box(), { target: { value: '"x, y", NET eng' } })
    fireEvent.keyDown(box(), { key: 'Enter' })
    expect(items()).toEqual(['net eng', 'x, y'])
    expect(screen.getByText('Added “x, y”. “net eng” is already in the list.')).toBeTruthy()
    expect(box().value).toBe('')
  })

  it('a pasted list becomes terms, one pasted term stays in the box', async () => {
    mockApi([]); renderScreen(); await openNew()
    const paste = (text) => fireEvent.paste(box(), { clipboardData: { getData: () => text } })
    expect(paste('just one')).toBe(true)
    expect(items()).toEqual([])
    expect(paste('a\nb, c\r\n')).toBe(false)
    expect(items()).toEqual(['a', 'b', 'c'])
  })

  it('switches a term off, moves and removes one, and sends the result', async () => {
    mockApi([GROUP]); renderScreen(); await edit('Group')
    expect(items()).toEqual(['net eng', 'x, y', 'cloud'])
    fireEvent.click(screen.getByLabelText('Move “cloud” up'))
    fireEvent.click(screen.getByLabelText('Search for “net eng”'))
    fireEvent.click(screen.getByLabelText('Remove “x, y”'))
    const p = await saved()
    expect(p.search_terms).toEqual([{ term: 'net eng', enabled: false }, { term: 'cloud', enabled: true }])
    expect(p.search_term).toBe('cloud')
  })

  it('a term can be retyped; a repeat is refused with a reason', async () => {
    mockApi([GROUP]); renderScreen(); await edit('Group')
    const retype = (from, to) => {
      fireEvent.click(screen.getByLabelText(`Change “${from}”`))
      const field = screen.getByLabelText(`Change “${from}”`)
      fireEvent.change(field, { target: { value: to } }); fireEvent.keyDown(field, { key: 'Enter' })
    }
    retype('cloud', 'cloud, senior')
    expect(items()).toEqual(['net eng', 'x, y', 'cloud, senior'])
    retype('cloud, senior', 'NET ENG')
    expect(items()).toEqual(['net eng', 'x, y', 'cloud, senior'])
    expect(screen.getByText(/“NET ENG” is already in the list/)).toBeTruthy()
  })

  it('Escape in the box clears the text and keeps the form', async () => {
    mockApi([]); renderScreen(); await openNew()
    fireEvent.change(box(), { target: { value: 'kept,' } })
    fireEvent.change(box(), { target: { value: 'half' } })
    fireEvent.keyDown(box(), { key: 'Escape' })
    fireEvent.keyDown(box(), { key: 'Escape' })
    expect(box().value).toBe('')
    expect(items()).toEqual(['kept'])
  })

  it('text still in the box is saved as a term; what cannot be added stops the save', async () => {
    mockApi([]); renderScreen(); await openNew()
    fireEvent.change(screen.getByPlaceholderText('e.g. TPM roles — Tier 1'), { target: { value: 'N' } })
    fireEvent.change(box(), { target: { value: 'x'.repeat(201) } })
    fireEvent.click(screen.getByText('Create search'))
    expect(await screen.findByText(/^Not created\. 1 term is longer than 200 characters/)).toBeTruthy()
    expect(api.post).not.toHaveBeenCalled()
    fireEvent.change(box(), { target: { value: 'net eng, cloud' } })
    expect((await created()).search_terms).toEqual(on('net eng', 'cloud'))
  })
})

describe('what is stored stays as it was', () => {
  it('a legacy term with commas is shown whole, saved unchanged, and split only on request', async () => {
    mockApi([ONE]); renderScreen(); await edit('One term')
    expect(items()).toEqual([ONE.search_term])
    const p = await saved()
    expect(p).toMatchObject({ search_term: ONE.search_term, search_terms: null, job_type: 'fulltime', job_types: null })
    expect(p).not.toHaveProperty('active')
  })

  it('Split makes one term per part', async () => {
    mockApi([{ ...ONE, search_term: 'a, b' }]); renderScreen(); await edit('One term')
    fireEvent.click(screen.getByText('Split into 2 terms'))
    expect((await saved()).search_terms).toEqual(on('a', 'b'))
  })

  it('Save and Duplicate send every field of a group back', async () => {
    const fields = { search_terms: GROUP.search_terms, search_term: 'net eng', job_types: ['fulltime', 'contract'], group_budget: 80, category: 'Core', priority: 3 }
    mockApi([{ ...GROUP, active: false }]); renderScreen(); await edit('Group')
    expect(await saved()).toMatchObject(fields)
    fireEvent.click(screen.getByTitle('More actions'))
    fireEvent.click(await screen.findByText('Duplicate'))
    await waitFor(() => expect(api.post).toHaveBeenCalled())
    expect(api.post.mock.calls[0][1]).toMatchObject({ ...fields, name: 'Group (copy)', active: false })
  })

  it('a one-term list made elsewhere stays a list', async () => {
    mockApi([{ ...ONE, search_terms: on('a'), job_types: ['contract'], job_type: 'contract', search_term: 'a' }]); renderScreen(); await edit('One term')
    expect(await saved()).toMatchObject({ search_terms: on('a'), job_types: ['contract'] })
  })

  it('another mode gets one term and no lists', async () => {
    mockApi([GROUP]); renderScreen(); await edit('Group')
    fireEvent.click(screen.getByLabelText('Mode'))
    fireEvent.click(await screen.findByRole('option', { name: 'Himalayas' }))
    const p = await saved()
    expect(p.search_term).toBe('net eng')
    expect(p).not.toHaveProperty('search_terms')
    expect(p).not.toHaveProperty('job_types')
  })

  it('the row of a one-term search reads as before, a group is counted', async () => {
    mockApi([{ ...ONE, search_term: 'tpm', location: 'Austin' }, GROUP]); renderScreen()
    expect(await screen.findByText('“tpm” · Austin · indeed')).toBeTruthy()
    expect(screen.getByText('3 terms (2 on) · Full-time, Contract · linkedin, indeed')).toBeTruthy()
    expect(screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)).toEqual(['Core1', 'No category1'])
  })
})

describe('new search', () => {
  it('excludes no titles unless asked, and keeps at least one job type', async () => {
    mockApi([]); renderScreen(); await openNew()
    fireEvent.change(screen.getByPlaceholderText('e.g. TPM roles — Tier 1'), { target: { value: 'N' } })
    const type = (name) => within(screen.getByRole('group', { name: 'Job types' })).getByRole('button', { name: new RegExp(name) })
    fireEvent.click(type('Full-time'))
    expect(screen.getByText('Keep at least one job type on.')).toBeTruthy()
    fireEvent.click(type('Contract'))
    expect(screen.getByText(/does not say whether a job is W-2/)).toBeTruthy()
    expect(await screen.findByText('4 requests a run')).toBeTruthy()
    expect(screen.getByText('Boards differ.')).toBeTruthy()
    const p = await created()
    expect(p.title_exclude_keywords).toEqual([])
    expect(p.job_types).toEqual(['fulltime', 'contract'])
    expect(p).not.toHaveProperty('active')
  })

  it('never shows the count of other terms beside the new ones', async () => {
    mockApi([]); renderScreen(); await openNew()
    const plain = api.get.getMockImplementation()
    const plan = (n) => ({ data: { terms: n, queries: n, requests: n * 7, notes: [], new_jobs_limit: 500 } })
    let answer
    api.get.mockImplementation((url, o) => (url === '/searches/query-plan' ? (o.params.terms === 6 ? new Promise((r) => { answer = () => r(plan(6)) }) : o.params.terms === 7 ? Promise.reject(new Error('down')) : Promise.resolve(plan(o.params.terms))) : plain(url, o)))
    const box = screen.getByPlaceholderText('e.g. technical program manager')
    const type = (t) => { fireEvent.change(box, { target: { value: t } }); fireEvent.keyDown(box, { key: 'Enter' }) }
    ;['a1', 'a2', 'a3', 'a4', 'a5'].forEach(type)
    expect(await screen.findByText('35 requests a run')).toBeTruthy()
    type('a6')
    expect(screen.getByText(/^6 terms on .*counting the requests/)).toBeTruthy()
    await waitFor(() => expect(answer).toBeTruthy()); answer()
    expect(await screen.findByText('42 requests a run')).toBeTruthy()
    type('a7')
    expect(await screen.findByText(/^7 terms on .*could not be counted/)).toBeTruthy()
  })

  it('the junior words are added only by the link', async () => {
    mockApi([]); renderScreen(); await openNew()
    fireEvent.change(screen.getByLabelText('Title exclude'), { target: { value: 'sales, Intern' } })
    fireEvent.click(screen.getByText('Also exclude junior, associate'))
    expect(screen.getByLabelText('Title exclude').value).toBe('sales, Intern, junior, associate')
    expect(screen.queryByText(/^Also exclude/)).toBeNull()
  })

  it('an example only fills the form; the search is created paused', async () => {
    mockApi([]); renderScreen(); await openNew()
    fireEvent.change(box(), { target: { value: 'my own,' } })
    const pick = (name) => { fireEvent.click(screen.getByText(/Start from an example/)); fireEvent.click(screen.getByRole('menuitem', { name: new RegExp(`^${name}`) })) }
    pick('Cleared roles'); pick('Contract')
    expect(items()).toEqual(['my own', 'systems administrator', 'network engineer', 'project manager', 'technical consultant'])
    expect(api.post).not.toHaveBeenCalled()
    expect(screen.getByText(/so it starts paused/)).toBeTruthy()
    expect(await created()).toMatchObject({ name: 'Contract', active: false, job_types: null, job_type: 'contract' })
  })
})

describe('runs', () => {
  const cooling = [{ source: 'linkedin', label: 'LinkedIn', until: new Date(Date.now() + 45 * 60000).toISOString(), reason: 'HTTP 429' }]

  it('says that the last run was stopped, with or without a warning', async () => {
    const run = { last_run_at: new Date().toISOString(), last_run_stopped: true }
    mockApi([{ ...ONE, ...run }, { ...GROUP, ...run, last_query_breakdown: BREAKDOWN },
      { ...ONE, ...run, id: 's3', name: 'Refused', last_source_errors: [{ source: 'indeed', label: 'Indeed', error: '403' }] },
      { ...ONE, ...run, id: 's4', name: 'Finished', last_run_stopped: false }]); renderScreen()
    expect(await screen.findByText(/last run just now, stopped$/)).toBeTruthy()
    expect(screen.getByText(/last run just now, stopped: 9 fetched, 4 new$/)).toBeTruthy()
    expect(screen.getByText('Indeed failed (403) on the last run · last run stopped')).toBeTruthy()
    expect(screen.getByText(/last run just now$/)).toBeTruthy()
  })

  it('shows the last run by term, with no results apart from failed and waiting', async () => {
    mockApi([{ ...GROUP, last_run_at: new Date().toISOString(), last_query_breakdown: BREAKDOWN, cooldowns: cooling }]); renderScreen()
    expect(await screen.findByText(/last run just now: 9 fetched, 4 new$/)).toBeTruthy()
    expect(screen.getByText(/LinkedIn is skipped until .* after too many requests \(HTTP 429\)$/)).toBeTruthy()
    await edit('Group')
    const table = within(screen.getByRole('table'))
    for (const word of ['Failed', 'Waiting', 'Found', 'No results']) expect(table.getByText(word)).toBeTruthy()
    expect(table.getByText('too many requests (HTTP 429)')).toBeTruthy()
    for (const text of ['4 new', '1 already in your feed', '1 filtered out', '1 left for the next run', '1 request failed', '1 not sent, board waiting']) expect(screen.getByText(text)).toBeTruthy()
    expect(screen.getByText(/other boards are still searched/)).toBeTruthy()
  })

  it('Stop asks once, and a run that had ended says so', async () => {
    mockApi([GROUP]); renderScreen()
    fireEvent.click(await screen.findByTitle(/^Run Group now/))
    api.post.mockRejectedValueOnce({ response: { status: 409, data: { detail: 'not_running' } } })
    fireEvent.click(await screen.findByRole('button', { name: 'Stop Group' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/searches/s2/stop'))
    expect(await screen.findByText('“Group” had already finished')).toBeTruthy()
  })

  it('a search that Run all is on gets a message and no spinner', async () => {
    mockApi([GROUP]); renderScreen()
    api.post.mockRejectedValue({ response: { status: 409, data: { detail: 'search_running' } } })
    fireEvent.click(await screen.findByTitle(/^Run Group now/))
    expect(await screen.findByText(/is being run by Run all right now/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Stop Group' })).toBeNull()
  })

  it('a search with every term off cannot run and says why', async () => {
    mockApi([{ ...GROUP, search_terms: GROUP.search_terms.map((t) => ({ ...t, enabled: false })) }]); renderScreen()
    expect(await screen.findByText(/^Every term is off/)).toBeTruthy()
    fireEvent.click(screen.getAllByTitle(/^Every term is off/).find((el) => el.textContent.includes('Run')))
    expect(api.post).not.toHaveBeenCalled()
  })
})

describe('the limit of new jobs of a search with one query', () => {
  const one = { ...ONE, sources: ['linkedin'], job_types: null }
  const limit = () => screen.queryByLabelText(/^New jobs per run/)
  it('is shown while it is set, also as it is cleared, and says what empty means', async () => {
    mockApi([{ ...one, group_budget: 2 }]); renderScreen(); await edit('One term')
    expect(limit().value).toBe('2')
    fireEvent.change(limit(), { target: { value: '' } })
    expect(limit().value).toBe('')
    expect(await screen.findByText(/The rest wait for the next run\. Empty = no limit\./)).toBeTruthy()
    expect((await saved()).group_budget).toBeNull()
  })
  it('is not offered to a search that sets none', async () => {
    mockApi([{ ...one, group_budget: null }]); renderScreen(); await edit('One term')
    expect(limit()).toBeNull()
  })
})

describe('what a stopped run leaves behind', () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }))
  afterEach(() => vi.useRealTimers())
  it.each([
    ['keyword', 'Jobs it had already fetched are kept'],
    ['apify', 'Nothing from this run was saved; the results Apify has already billed are lost'],
    ['freehire', 'Nothing from this run was saved'],
  ])('%s', async (search_mode, said) => {
    mockApi([{ ...ONE, name: 'S', search_mode }]); renderScreen()
    fireEvent.click(await screen.findByTitle(/^Run S now/))
    active = [{ job_type: 'search_run', scope_key: 's1' }]
    const stop = await screen.findByRole('button', { name: 'Stop S' })
    expect(/Apify has already billed are lost/.test(stop.title)).toBe(search_mode === 'apify')
    fireEvent.click(stop)
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/searches/s1/stop'))
    active = []
    await act(async () => { await vi.advanceTimersByTimeAsync(10000) })
    expect(await screen.findByText(`“S” stopped. ${said}`)).toBeTruthy()
  })
})

describe('Test of a group', () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }))
  afterEach(() => vi.useRealTimers())
  const start = async (result) => {
    mockApi([GROUP])
    api.post.mockResolvedValue({ status: 202, data: { run_id: 'r1' } })
    const get = api.get.getMockImplementation()
    api.get.mockImplementation((path) => (path === '/searches/test-result/r1' ? Promise.resolve({ status: 200, data: result }) : get(path)))
    renderScreen()
    fireEvent.click(await screen.findByTitle(/^Preview run/))
    expect(await screen.findByText(/^testing now/)).toBeTruthy()
    await act(async () => { await vi.advanceTimersByTimeAsync(3100) })
    return within(await screen.findByRole('dialog'))
  }

  it('shows the terms that found each job, the preview limit and a table by term', async () => {
    const modal = await start({ raw_count: 1, after_filter: 1, source_breakdown: { indeed: 1 }, preview_note: 'At most 25', query_breakdown: BREAKDOWN,
      jobs: [{ title: 'Engineer', company: 'Acme', source: 'indeed', kept: true, matched_queries: ['net eng', 'cloud'] }],
      config: { search_term: 'net eng', search_terms: ['net eng', 'cloud'], job_types: ['fulltime', 'contract'], results_wanted: 25 } })
    expect(modal.getByText('found by “net eng”, “cloud”')).toBeTruthy()
    expect(modal.getByText('At most 25')).toBeTruthy()
    expect(modal.getByText('2 terms · Full-time, Contract · 25 per term and board')).toBeTruthy()
    fireEvent.click(modal.getByText('By term (2)'))
    expect(modal.getByText('No results')).toBeTruthy()
  })

  it('a Test that failed everywhere still shows how each request went', async () => {
    const modal = await start({ error: 'Every query failed: LinkedIn: 429', query_breakdown: BREAKDOWN, jobs: [] })
    expect(modal.getByText('Every query failed: LinkedIn: 429')).toBeTruthy()
    expect(modal.getByRole('table')).toBeTruthy()
  })
})

describe('several searches together', () => {
  it('pauses the ticked ones; one that fails stays ticked and says why', async () => {
    mockApi([{ ...ONE, name: 'A', id: 'a' }, { ...ONE, name: 'B', id: 'b' }, { ...ONE, name: 'C', id: 'c', active: false }]); renderScreen()
    fireEvent.click(await screen.findByText('Select'))
    fireEvent.click(screen.getByText('Select all'))
    api.patch.mockImplementation((path) => (path.endsWith('/b') ? Promise.reject({ response: { data: { detail: 'no luck' } } }) : Promise.resolve({ data: {} })))
    fireEvent.click(within(screen.getByRole('toolbar')).getByText('Pause'))
    expect(await screen.findByText('Still active: no luck')).toBeTruthy()
    expect(api.patch.mock.calls).toEqual([['/searches/a', { active: false }], ['/searches/b', { active: false }]])   // C was paused already
    expect(screen.getByText(/^Paused 1 of 2 searches/)).toBeTruthy()
    expect(screen.getByLabelText('Select “B”').getAttribute('aria-checked')).toBe('true')
    expect(screen.getByLabelText('Select “A”').getAttribute('aria-checked')).toBe('false')
  })

  it('asks before resuming a search that costs money', async () => {
    mockApi([{ ...ONE, name: 'Free', id: 'a', active: false }, { ...ONE, name: 'Paid', id: 'b', search_mode: 'apify', active: false }]); renderScreen()
    fireEvent.click(await screen.findByText('Select'))
    fireEvent.click(screen.getByText('Select all'))
    fireEvent.click(within(screen.getByRole('toolbar')).getByText('Resume'))
    expect(await screen.findByText(/Apify bills your account for every run of “Paid”/)).toBeTruthy()
    expect(api.patch).not.toHaveBeenCalled()
  })
})
