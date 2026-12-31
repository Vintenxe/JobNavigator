import { describe, it, expect, beforeEach } from 'vitest'
import { FILTER_DEFAULTS, cleanFilters, filterParams, hiddenUnknowns, moreCount, onlyStatus, sameFilters } from '../feedFilters'
import { EXAMPLES, MAX_VIEWS, VIEWS_KEY, addView, deleteView, isCurrent, loadViews, nameProblem, renameView, storeViews } from '../savedViews'

const ID = '0b0e7a52-9a3c-4b6e-8f2d-1c2d3e4f5a6b'
const f = (o = {}) => ({ ...FILTER_DEFAULTS, ...o })

describe('feed filters', () => {
  it('sends what it sent before for the older filters', () => {
    expect(filterParams(FILTER_DEFAULTS)).toEqual({ status: 'new' })
    expect(filterParams(f({ status: [], company: ['A', 'B'], link_kind: ['direct'], open_state: ['open'], min_score: '70', min_salary: '150', max_salary: '200' }), { title: 'eng', searchId: ID }))
      .toEqual({ company: 'A,B', link_kind: 'direct,easy_apply', open_state: 'open', min_score: '70', min_salary: 150000, max_salary: 200000, title_search: 'eng', search_id: ID })
    expect(filterParams(f({ open_state: ['open', 'closed'] }))).toEqual({ status: 'new' })
  })
  it('sends the new ones under the names the API takes', () => {
    expect(filterParams(f({ salary_state: ['estimated', 'unknown'], min_salary: '100', keep_unknown_pay: true, employment_type: ['contract', 'unknown'], clearance: ['any'],
      posted_within: '7', posted_unknown: true, score_state: ['stale'], found_by: [ID, 'none'], repeats: 'only' }))).toEqual({
      status: 'new', min_salary: 100000, include_unknown_salary: true, salary_state: 'estimated,unknown', employment_type: 'contract,unknown', clearance: 'any',
      posted_within: '7,unknown', score_state: 'stale', matched_search: `${ID},none`, possible_copy: true })
    expect(filterParams(f({ repeats: 'hide' })).possible_copy).toBe(false)
    // "keep" means nothing without a range or a date
    expect(filterParams(f({ keep_unknown_pay: true, posted_unknown: true }))).toEqual({ status: 'new' })
  })
  it('reads filters stored by an older version, and drops what the server would refuse', () => {
    expect(cleanFilters({ status: ['saved'], min_score: 70 })).toEqual(f({ status: ['saved'], min_score: '70' }))
    expect(cleanFilters(null)).toEqual(FILTER_DEFAULTS)
    expect(cleanFilters({ clearance: ['secret', 'cosmic'], posted_within: '9999', found_by: ['x', ID], repeats: 'yes', company: 'Acme', score_state: [1] }))
      .toEqual(f({ clearance: ['secret'], found_by: [ID] }))
  })
  it('counts and compares', () => {
    expect(moreCount(f({ clearance: ['any'], posted_within: '7', posted_unknown: true }))).toBe(2)
    expect(onlyStatus(f({ status: [] }))).toBe(true)
    expect(onlyStatus(f({ repeats: 'hide' }))).toBe(false)
    expect(sameFilters(f({ company: ['A', 'B'] }), f({ company: ['B', 'A'] }))).toBe(true)
  })
  it('names the jobs a filter hides only because they do not say, with a way back', () => {
    expect(hiddenUnknowns(FILTER_DEFAULTS, { clearance: 9 })).toEqual([])
    const h = hiddenUnknowns(f({ min_salary: '100', employment_type: ['contract'], clearance: ['unknown', 'secret'], posted_within: '7' }), { employment_type: 1, clearance: 5, posted: 3 })
    expect(h.map((x) => x.text)).toEqual(['jobs without a yearly US pay figure', '1 job without a stated employment type', '3 jobs without a posting date'])
    expect(h[1].patch).toEqual({ employment_type: ['contract', 'unknown'] })
    expect(hiddenUnknowns(f({ employment_type: ['contract'] }), { employment_type: 0 })).toEqual([])
    expect(hiddenUnknowns(f({ max_salary: '100', keep_unknown_pay: true }))).toEqual([])
  })
})

describe('saved views', () => {
  beforeEach(() => localStorage.clear())
  const state = { filters: f({ clearance: ['any'], min_score: '70' }), sort: 'date', title: 'eng' }
  it('save, read back, rename, delete', () => {
    let v = addView([], ' Cleared ', state)
    expect(storeViews(v)).toBe(true)
    expect(loadViews()).toEqual(v)
    expect(v[0].name).toBe('Cleared'); expect(isCurrent(v[0], state)).toBe(true); expect(isCurrent(v[0], { ...state, sort: 'score' })).toBe(false)
    v = renameView(v, v[0].id, 'Secret'); expect(v[0].name).toBe('Secret')
    expect(deleteView(v, v[0].id)).toEqual([])
  })
  it('refuses an empty or a taken name, but not its own', () => {
    const v = addView([], 'Cleared', state)
    expect(nameProblem(v, '  ')).toBe('Type a name')
    expect(nameProblem(v, 'CLEARED')).toContain('exists')
    expect(nameProblem(v, 'CLEARED', v[0].id)).toBe('')
    expect(nameProblem(v, 'x'.repeat(61))).toContain('60')
  })
  it('survives broken storage', () => {
    for (const bad of ['{', '{}', '[null, 3, {"name": ""}]']) { localStorage.setItem(VIEWS_KEY, bad); expect(loadViews()).toEqual([]) }
    localStorage.setItem(VIEWS_KEY, JSON.stringify([{ name: 'A', filters: { score_state: ['bogus'] }, sort: 'drop table' }]))
    expect(loadViews()[0]).toMatchObject({ name: 'A', sort: 'score', filters: FILTER_DEFAULTS })
    localStorage.setItem(VIEWS_KEY, JSON.stringify(Array.from({ length: MAX_VIEWS + 5 }, (_, i) => ({ name: `v${i}` }))))
    expect(loadViews()).toHaveLength(MAX_VIEWS)
  })
  it('the examples hold only values the server takes, and none is stored', () => {
    EXAMPLES.forEach((e) => expect(cleanFilters(e.filters)).toEqual(e.filters))
    expect(loadViews()).toEqual([])
  })
})
