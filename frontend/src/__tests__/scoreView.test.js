import { describe, it, expect } from 'vitest'
import { blockers, breakdownRows, keywords, lines, provenance, requirementClass, requirementCounts, requirementRows, requirementStatus, requirementSummary, scoreState, staleText } from '../scoreView'

describe('score state', () => {
  it('takes the server state, and a run this page knows about wins', () => {
    for (const s of ['unscored', 'scoring', 'failed', 'scored', 'stale', 'skipped']) expect(scoreState({ score_state: s })).toBe(s)
    expect(scoreState({ score_state: 'failed' }, true)).toBe('scoring')
    // an older server
    expect(scoreState({ cv_scores: { A: 70 } })).toBe('scored')
    expect(scoreState({ cv_scores: { _skipped: true } })).toBe('unscored')
    expect(scoreState(null)).toBe('unscored')
  })
  it('gives the reasons in words, an unknown one too', () => {
    expect(staleText([])).toBe('')
    expect(staleText(['resume_changed'])).toBe('the résumé changed since this score')
    expect(staleText(['resume_changed', 'context_changed', 'posting_changed']))
      .toBe('the résumé changed, your Persona facts or preferences changed and the posting changed since this score')
    expect(staleText(['later_reason', 'another'])).toBe('something it was based on changed since this score')
  })
})

describe('provenance', () => {
  const full = { depth: 'full', run_depth: 'full', report_current: true, model: 'm-1', scored_at: '2026-12-01T10:00:00Z', stale: [] }
  it('a current Full report needs no warning', () => {
    const p = provenance(full, true)
    expect(p.line).toMatch(/^Full score with a report, by m-1, /)
    expect(p.notes).toEqual([]); expect(p.stale).toBe('')
  })
  it('a Light score over an older report says that the report is from an earlier score', () => {
    const p = provenance({ ...full, depth: 'light', run_depth: 'light', report_current: false }, true)
    expect(p.line).toMatch(/^Light score/)
    expect(p.notes[0].text).toContain('from an earlier score')
  })
  it('explains a missing report by how the score was made', () => {
    expect(provenance({ ...full, depth: 'light', run_depth: 'light', report_current: false }, false).notes[0].text).toContain('A Light score has no report')
    expect(provenance({ ...full, depth: 'light', run_depth: 'full', report_current: false }, false).notes[0].text).toContain('describes the best résumé, not this one')
  })
  it('an old score without a record claims nothing', () => {
    const p = provenance(undefined, true)
    expect(p.line).toContain('unknown'); expect(p.stale).toBe(''); expect(p.notes).toEqual([])
  })
  it('names cut text and an own schema', () => {
    expect(provenance({ ...full, truncated: true, validation: 'custom' }, true).notes).toHaveLength(2)
  })
})

describe('requirements', () => {
  const rows = [
    { status: 'met', matched: true }, { status: 'partial', matched: false }, { status: 'not_met', matched: false },
    { status: 'unverified', matched: false }, { matched: true }, { matched: false }, { matched: null }, {}, { status: 'odd', matched: false },
  ]
  it('reads status first; an old matched:false is not a rejection, and unknown is unknown', () => {
    expect(rows.map(requirementStatus)).toEqual(['met', 'partial', 'not_met', 'unverified', 'met', 'not_matched', 'unverified', 'unverified', 'unverified'])
  })
  it('counts add up and agree with the rows each view shows', () => {
    const c = requirementCounts(rows)
    expect(c.met + c.partial + c.not_met + c.not_matched + c.unverified).toBe(c.total)
    expect(requirementRows(rows, 'gaps')).toHaveLength(c.gaps)
    expect(requirementRows(rows, 'unverified')).toHaveLength(c.unverified)
    expect(requirementRows(rows, 'all')).toHaveLength(9)
    expect(requirementSummary(c)).toBe('2 of 9 met · 1 partly met · 1 not met · 1 not matched · 4 not verified')
    expect(requirementSummary(requirementCounts(null))).toBe('0 of 0 met')
  })
  it('classification, else the older severity', () => {
    expect(requirementClass({ classification: 'duty' })).toBe('Duty')
    expect(requirementClass({ severity: 'Preferred' })).toBe('Preferred')
    expect(requirementClass({ severity: 'high' })).toBe('')
  })
})

describe('findings', () => {
  it('blockers may be strings or objects; empty ones go', () => {
    expect(blockers(['Must relocate', { text: 'Part-time only', evidence: '20 hours', kind: 'employment_type' }, { text: '' }, null, { evidence: 'x' }])).toEqual([
      { text: 'Must relocate', evidence: '', kind: '' }, { text: 'Part-time only', evidence: '20 hours', kind: 'Employment type' }])
    expect(blockers('none')).toEqual([])
    expect(lines(['a', ' ', { text: 'b' }, null])).toEqual(['a', 'b'])
  })
  it('reads the forms a schema of the user\'s own may give them', () => {
    expect(blockers('Needs a licence you do not hold')).toEqual([{ text: 'Needs a licence you do not hold', evidence: '', kind: '' }])
    for (const none of ['none', 'None.', 'N/A', 'None identified', '', ' ', null, 7, { a: 1 }]) expect(blockers(none)).toEqual([])
    expect(blockers('None of the required licences is held')).toHaveLength(1)
    expect(lines('Ask about travel')).toEqual(['Ask about travel'])
    expect(keywords(['a', { text: 'b' }, 3])).toEqual(['a', 'b', '3'])
    expect(keywords({ tools: ['Linux', 'BGP'], methods: ['Agile'], other: null })).toEqual(['Linux', 'BGP', 'Agile'])
    expect(keywords('Linux, BGP')).toEqual(['Linux, BGP'])
    expect(keywords(undefined)).toEqual([])
  })
  it('requirements that are not a list count as none', () => {
    for (const odd of ['Most are met.', { a: 'b' }, null]) {
      expect(requirementCounts(odd).total).toBe(0)
      expect(requirementRows(odd, 'all')).toEqual([])
    }
  })
})

describe('breakdown', () => {
  it('only the five standard parts are out of 20', () => {
    expect(breakdownRows({ skills: 15, experience: 10 }).map((r) => r.max)).toEqual([20, 20])
    expect(breakdownRows({ culture_fit: 7, skills: 15 })).toEqual([{ label: 'culture fit', value: 7, max: null }, { label: 'skills', value: 15, max: null }])
    expect(breakdownRows({ skills: 35 })[0].max).toBeNull()
    expect(breakdownRows({ skills: 15 }, 'custom')[0].max).toBeNull()
    expect(breakdownRows({ skills: 'good' })).toEqual([])
    expect(breakdownRows(null)).toEqual([])
  })
})
