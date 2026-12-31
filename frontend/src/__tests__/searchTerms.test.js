// The terms parser and rules, against the cases the backend is tested with.
import { describe, it, expect } from 'vitest'
import fixture from '../../../backend/tests/fixtures/search_terms.json'
import { EXAMPLES, JOB_TYPES, MAX_TERMS, MAX_TERM_CHARS, addTyped, formatTerms, inOpenQuote, normalizeTerms, parseTerms } from '../searchTerms'

const on = (...terms) => terms.map((term) => ({ term, enabled: true }))

describe('shared cases', () => {
  it('has the same limits', () => {
    expect([MAX_TERMS, MAX_TERM_CHARS]).toEqual([fixture.limits.terms, fixture.limits.characters])
  })
  it.each(fixture.parse.map((c) => [c.name, c]))('parse: %s', (_, c) => expect(parseTerms(c.input)).toEqual(c.terms))
  it.each(fixture.normalize.map((c) => [c.name, c]))('normalize: %s', (_, c) => expect(normalizeTerms(c.input)).toEqual(c.terms))
  it.each(fixture.errors.map((c) => [c.name, c]))('error: %s', (_, c) => {
    let code = null
    try { normalizeTerms(c.input) } catch (e) { code = e.code }
    expect(code).toBe(c.code)
  })
  it.each(fixture.parse.map((c) => [c.name, c]))('written out and read back: %s', (_, c) => {
    expect(parseTerms(formatTerms(c.terms))).toEqual(c.terms)
  })
})

describe('a comma typed in the box', () => {
  it.each([['network', false], ['"Engineer', true], ['a, "Engineer', true], ['"Engineer, Network"', false],
    ['5" pipe', false], ['"a" AND b', false], ['', false]])('%s', (text, open) => expect(inOpenQuote(text)).toBe(open))
})

describe('adding typed text', () => {
  it('adds, keeps the first spelling and says what was there already', () => {
    const r = addTyped(on('Network Engineer'), 'sysadmin, NETWORK engineer, linux')
    expect(r.terms).toEqual(on('Network Engineer', 'sysadmin', 'linux'))
    expect(r).toMatchObject({ rest: '', bad: false, note: 'Added 2 terms. “Network Engineer” is already in the list.' })
  })
  it('turns a term on again that was off', () => {
    const r = addTyped([{ term: 'a', enabled: false }], 'A')
    expect(r.terms).toEqual(on('a'))
    expect(r.note).toContain('is on again')
  })
  it('hands back what does not fit, so nothing typed is lost', () => {
    const full = on(...Array.from({ length: 24 }, (_, i) => `t${i}`))
    const r = addTyped(full, 'one, "x, y", three')
    expect(r.terms).toHaveLength(25)
    expect(r.rest).toBe('"x, y", three')
    expect(r.bad).toBe(true)
    expect(r.note).toMatch(/at most 25 terms, so 2 were not added/)
    expect(addTyped([], 'x'.repeat(201))).toMatchObject({ terms: [], rest: 'x'.repeat(201), bad: true })
  })
  it('does not change the list it was given', () => {
    const before = [{ term: 'a', enabled: false }]
    addTyped(before, 'a')
    expect(before[0].enabled).toBe(false)
  })
})

describe('examples', () => {
  it.each(EXAMPLES.map((x) => [x.label, x]))('%s is a valid list of known job types', (_, x) => {
    expect(normalizeTerms(x.terms)).toEqual(on(...x.terms))
    expect(x.job_types.every((t) => JOB_TYPES.some(([k]) => k === t))).toBe(true)
  })
})
