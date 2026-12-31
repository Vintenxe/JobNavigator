// resumeLayout.js decides which sections the editor lists. The PDF, Word, scoring and tailoring ask
// backend/resume_document.py the same question, so both must answer the shared fixture alike.
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, it, expect } from 'vitest'
import {
  addCustomSection, cleanLabel, customSection, hasOwnLayout, isReordered, moveItem, moveSection, newId, newItem,
  removeCustomSection, renameSection, resetOrder, resolveSections, setHidden,
} from '../resumeLayout'

const fixture = JSON.parse(readFileSync(resolve(process.cwd(), '../backend/tests/fixtures/resume_layout.json'), 'utf8'))
const LEGACY = ['summary', 'experience', 'skills', 'education', 'projects', 'publications']
const idsOf = (d) => resolveSections(d).map((s) => s.id)
const clone = (d) => JSON.parse(JSON.stringify(d))
const doc = (extra) => ({ summary: 'S', skills: { Core: 'a' }, odd: { kept: 1 }, ...extra })
const CERT = { id: 'custom:ab12cd34', title: 'Certifications', items: [{ id: 'i1', type: 'text', text: 'CKA' }] }

describe('resolveSections agrees with the backend', () => {
  it('has cases to check', () => expect(fixture.cases.length).toBeGreaterThan(10))
  it.each(fixture.cases.map((c) => [c.name, c]))('%s', (_, c) => {
    expect(resolveSections(c.data).map(({ id, kind, label, hidden }) => ({ id, kind, label, hidden }))).toEqual(c.expected)
  })
  it('reads anything that is not a document as an empty one', () => {
    for (const d of [null, undefined, [], 'x', 3]) expect(idsOf(d)).toEqual(LEGACY)
  })
})

describe('moving, hiding, renaming', () => {
  it('a move stores every section, so nothing else changes place', () => {
    const d = doc()
    moveSection(d, 'skills', 1)
    expect(idsOf(d)).toEqual(['summary', 'skills', 'experience', 'education', 'projects', 'publications'])
    expect(d.section_layout).toHaveLength(6)
    expect(isReordered(d)).toBe(true)
  })
  it('a move past either end, or of an unknown section, writes nothing', () => {
    const d = doc()
    moveSection(d, 'summary', -1); moveSection(d, 'publications', 6); moveSection(d, 'nope', 0); moveSection(d, 'skills', 2)
    expect(d).toEqual(doc())
  })
  it('hiding keeps the place and the content', () => {
    const d = doc()
    setHidden(d, 'skills', true)
    expect(idsOf(d)).toEqual(LEGACY)
    expect(resolveSections(d).filter((s) => s.hidden).map((s) => s.id)).toEqual(['skills'])
    expect(d.skills).toEqual({ Core: 'a' })
    setHidden(d, 'skills', false)
    expect(resolveSections(d).some((s) => s.hidden)).toBe(false)
  })
  it('a built-in section takes a heading, and its own name or a blank one takes it off again', () => {
    const d = doc()
    renameSection(d, 'skills', '  Core\nskills ')
    expect(resolveSections(d)[2]).toMatchObject({ name: 'Skills', label: 'Core skills', customLabel: 'Core skills' })
    renameSection(d, 'skills', 'Skills')
    expect(resolveSections(d)[2].customLabel).toBe('')
    renameSection(d, 'skills', 'X'); renameSection(d, 'skills', '   ')
    expect(resolveSections(d)[2].label).toBe('Skills')
  })
  it('an added section is renamed by its title, and never to nothing', () => {
    const d = doc({ custom_sections: [clone(CERT)], section_layout: [{ id: CERT.id, label: 'Old' }] })
    renameSection(d, CERT.id, 'Licences')
    expect(d.custom_sections[0].title).toBe('Licences')
    expect(resolveSections(d).find((s) => s.id === CERT.id).label).toBe('Licences')
    renameSection(d, CERT.id, '  ')
    expect(d.custom_sections[0].title).toBe('Licences')
  })
  it('a heading is one line of at most 120 characters', () => {
    expect(cleanLabel('x'.repeat(200))).toHaveLength(120)
    expect(cleanLabel('a\t\nb')).toBe('a b')
  })
  it('rows keep the keys this app does not know', () => {
    const d = doc({ section_layout: [{ id: 'skills', note: 'mine' }] })
    moveSection(d, 'skills', 2)
    expect(d.section_layout.find((r) => r.id === 'skills')).toEqual({ id: 'skills', note: 'mine' })
  })
})

describe('resetOrder', () => {
  it('without names or hidden sections the document is as it was before', () => {
    const d = doc()
    moveSection(d, 'skills', 0); resetOrder(d)
    expect(d).toEqual(doc())
  })
  it('keeps hidden sections hidden, names, and every added section with its content', () => {
    const d = doc({ custom_sections: [clone(CERT)] })
    moveSection(d, CERT.id, 0); setHidden(d, 'projects', true); renameSection(d, 'skills', 'Core')
    resetOrder(d)
    expect(idsOf(d)).toEqual([...LEGACY, CERT.id])
    expect(isReordered(d)).toBe(false)
    expect(resolveSections(d).filter((s) => s.hidden).map((s) => s.id)).toEqual(['projects'])
    expect(resolveSections(d)[2].label).toBe('Core')
    expect(d.custom_sections).toEqual([CERT])
  })
})

describe('added sections', () => {
  it('goes last, with an id the server accepts', () => {
    const d = doc()
    const id = addCustomSection(d, 'Certifications')
    expect(id).toMatch(/^custom:[a-z0-9]{8,64}$/)
    expect(idsOf(d)).toEqual([...LEGACY, id])
    expect(customSection(d, id)).toEqual({ id, title: 'Certifications', items: [] })
    expect(hasOwnLayout(d)).toBe(true)
  })
  it('removing it leaves no trace', () => {
    const d = doc()
    const id = addCustomSection(d, 'X')
    moveSection(d, id, 0); removeCustomSection(d, id)
    expect(idsOf(d)).toEqual(LEGACY)
    expect(d).not.toHaveProperty('custom_sections')
    expect(d.section_layout.some((r) => r.id === id)).toBe(false)
  })
  it('ids work without crypto (an install opened over plain http)', () => {
    const real = Object.getOwnPropertyDescriptor(globalThis, 'crypto')
    Object.defineProperty(globalThis, 'crypto', { value: undefined, configurable: true })
    try { expect(newId()).toMatch(/^[a-f0-9]{12}$/) } finally { if (real) Object.defineProperty(globalThis, 'crypto', real); else delete globalThis.crypto }
  })
  it('new items have the shape the renderers read', () => {
    expect(newItem('text')).toMatchObject({ type: 'text', text: '' })
    expect(newItem('bullets')).toMatchObject({ type: 'bullets', bullets: [''] })
    expect(Object.keys(newItem('entry'))).toEqual(['id', 'type', 'title', 'subtitle', 'date', 'location', 'description', 'bullets'])
  })
})

it('moveItem moves within the list and ignores the rest', () => {
  const a = [1, 2, 3]
  moveItem(a, 2, 0); expect(a).toEqual([3, 1, 2])
  moveItem(a, 0, 3); moveItem(a, -1, 0); moveItem(null, 0, 1); expect(a).toEqual([3, 1, 2])
})
