import { describe, it, expect } from 'vitest'
import { ESTIMATE_TITLE, closesText, closingPassed, dayText, employmentText, factLine, foundBy, payLabel, payText, repeatText } from '../jobFacts'

const usd = (min, max, period = 'year') => ({ min, max, currency: 'USD', period })

describe('pay', () => {
  it('reads as stated, in its own currency and period', () => {
    expect(payText(usd(120000, 150000))).toBe('$120K - $150K')
    expect(payText(usd(120000, 150000), { full: true })).toBe('$120,000 - $150,000 a year')
    expect(payText(usd(45, 60.5, 'hour'))).toBe('$45 - $60.5/hour')
    expect(payText({ min: 70000, max: 90000, currency: 'CAD', period: 'year' })).toBe('CAD 70K - 90K')
    expect(payText({ min: 5000, max: 5000, currency: 'EUR', period: 'month' }, { full: true })).toBe('EUR 5,000 a month')
  })
  it('keeps one-sided pay one-sided', () => {
    expect(payText(usd(95000, null))).toBe('from $95K')
    expect(payText(usd(null, 60, 'hour'))).toBe('up to $60/hour')
  })
  it('says when the currency or the period is not known, and never rounds a small figure to 0K', () => {
    expect(payText({ min: 50, max: 60, currency: null, period: null }, { full: true })).toBe('50 - 60, period not stated, currency not stated')
    expect(payText(usd(900, 900))).toBe('$900')
    expect(payText(null)).toBe('')
    expect(payText({ min: null, max: null })).toBe('')
  })
  it('labels an estimate, and says plainly when nothing is known', () => {
    const est = payLabel({ pay: null, salary_state: 'estimated', salary_source: 'lca_estimate', salary_min: 118000, salary_max: 118000 })
    expect(est).toMatchObject({ text: '$118K (estimate)', estimate: true, title: ESTIMATE_TITLE })
    // stated pay wins over the yearly columns, which may hold the estimate
    expect(payLabel({ pay: usd(50, 60, 'hour'), salary_state: 'posted', salary_min: 118000, salary_max: 118000 }).text).toBe('$50 - $60/hour')
    expect(payLabel({ pay: null, salary_state: 'unknown' })).toMatchObject({ text: 'Pay not stated', unknown: true })
    expect(payLabel(null).unknown).toBe(true)
  })
})

describe('dates', () => {
  it('shows the stated day whatever the zone, and only calls a date passed once the day is over', () => {
    expect(dayText('2026-12-03T00:00:00+00:00')).toMatch(/3/)
    expect(closingPassed('2026-12-03T00:00:00+00:00', Date.UTC(2026, 11, 3, 23, 59))).toBe(false)
    expect(closingPassed('2026-12-03T00:00:00+00:00', Date.UTC(2026, 11, 4))).toBe(true)
    expect(closesText('2026-12-03T00:00:00+00:00', Date.UTC(2027, 0, 1))).toMatch(/^closing date .* has passed$/)
    expect(dayText('not a date')).toBe('')
  })
})

describe('facts', () => {
  it('names only what is known', () => {
    expect(factLine({})).toEqual([])
    expect(factLine({ employment_types: ['fulltime', 'contract'], clearance: { level: 'ts_sci' }, requisition_id: 'R-1' }))
      .toEqual(['Full-time, Contract', 'TS/SCI clearance', 'Requisition R-1'])
    expect(factLine({ clearance: { level: 'unspecified' } })).toEqual(['Clearance mentioned, level not named'])
    expect(factLine({ clearance: { level: 'none_required' } })).toEqual(['No clearance required'])
    expect(employmentText({ employment_types: ['newkind'] })).toBe('newkind')
  })
  it('groups the finds by search, with every term and board', () => {
    const f = foundBy({ matched_by: [
      { source: 'a', search_id: '1', search_name: 'One', query: 'x', first_seen_at: '2026-12-02', last_seen_at: '2026-12-03', times_seen: 2 },
      { source: 'b', search_id: '1', search_name: 'One', query: 'y', first_seen_at: '2026-12-01', last_seen_at: '2026-12-05', times_seen: 1 },
      { source: 'a', search_id: null, search_name: null, query: 'z', first_seen_at: '2026-12-01', last_seen_at: null, times_seen: null },
      { source: 'direct', search_id: null, search_name: null, query: null, first_seen_at: null, last_seen_at: null, times_seen: 1 },
    ] }, (s) => s.toUpperCase())
    expect(f).toHaveLength(3)
    expect(f[0]).toMatchObject({ name: 'One', terms: ['x', 'y'], sources: ['A', 'B'], first: '2026-12-01', last: '2026-12-05', times: 3 })
    expect(f[1]).toMatchObject({ name: 'A search deleted since', terms: ['z'], times: 1 })
    expect(f[2]).toMatchObject({ name: 'DIRECT', terms: [] })
    expect(foundBy({})).toEqual([])
  })
  it('names the job a possible repeat repeats by what differs', () => {
    expect(repeatText({ company: 'Acme', location: 'Boston', requisition_id: 'R-2', possible_copy_of: { id: '1', title: 'Engineer', company: 'Acme', location: 'Denver', requisition_id: 'R-1' } }))
      .toBe('“Engineer”, Denver, requisition R-1')
    expect(repeatText({ possible_copy_of: null })).toBe('')
  })
})
