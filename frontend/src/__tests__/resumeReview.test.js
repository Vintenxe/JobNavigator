// The tailoring review: what it lists, and what the document holds afterwards.
import { describe, it, expect } from 'vitest'
import { applyReview, bulletMarks, computeChanges, matchEntries, reviewCounts, reviewLabel, reviewSummary, suggestionKey, wordDiff } from '../resumeReview'

const clone = (v) => JSON.parse(JSON.stringify(v))
const ACME = { company: 'Acme', title: 'Engineer', date: '2020 – 2022', location: 'Berlin', description: '', bullets: ['Built the billing service', 'Ran the on-call rota'] }
const GLOBEX = { company: 'Globex', title: 'Senior Engineer', date: '2022 – Present', location: '', description: 'Payments team', bullets: ['Cut deploy time by half', 'Led four engineers'] }
const BASE = {
  header: { name: 'Dana' }, summary: 'Engineer with ten years in payments',
  experience: [GLOBEX, ACME], skills: { Languages: 'Python, Go', 'Node.js': 'Express', Cloud: 'AWS' },
  education: [{ school: 'TU Berlin', degree: 'BSc', years: '2010' }], projects: [{ name: 'Ledger', description: 'A ledger', url: '', bullets: ['Open source'] }],
  publications: [], odd: { kept: true },
}
const copyOf = (fn) => { const d = clone(BASE); fn?.(d); return d }
const kinds = (base, copy) => computeChanges(base, copy).map((c) => `${c.kind} ${c.where}`)
const all = (changes) => Object.fromEntries(changes.map((c) => [c.key, true]))
// declining everything must give the base text back
const restores = (copy) => expect(applyReview(BASE, copy, { declined: all(computeChanges(BASE, copy)) })).toEqual(BASE)

describe('computeChanges', () => {
  it('an untouched copy has none, and nothing to compare gives none', () => {
    expect(computeChanges(BASE, copyOf())).toEqual([])
    expect(computeChanges(null, copyOf())).toEqual([])
    expect(computeChanges(BASE, null)).toEqual([])
  })
  it('a rewritten summary and bullet show the changed words', () => {
    const copy = copyOf((d) => { d.summary = 'Engineer with ten years in fintech'; d.experience[1].bullets[0] = 'Built the invoicing service' })
    const [s, b] = computeChanges(BASE, copy)
    expect(s).toMatchObject({ kind: 'modified', where: 'Summary', removed: 'payments', added: 'fintech' })
    expect(b).toMatchObject({ kind: 'modified', where: 'Experience · Acme · bullet 1', removed: 'billing', added: 'invoicing' })
    restores(copy)
  })
  it('a moved role is compared with itself, not with the role in its old place', () => {
    const copy = copyOf((d) => { d.experience.reverse() })
    expect(computeChanges(BASE, copy)).toEqual([])
    copy.experience[0].bullets[1] = 'Ran the on-call rota for six services'
    const [c, ...rest] = computeChanges(BASE, copy)
    expect(rest).toEqual([])
    expect(c.where).toBe('Experience · Acme · bullet 2')
    const back = applyReview(BASE, copy, { declined: { [c.key]: true } })
    expect(back.experience.map((e) => e.company)).toEqual(['Acme', 'Globex'])
    expect(back.experience[0]).toEqual(ACME)
    expect(back.experience[1]).toEqual(GLOBEX)
  })
  it('a role inserted in the base does not shift the others', () => {
    const base = copyOf((d) => { d.experience.unshift({ company: 'Initech', title: 'Lead', date: '2024', bullets: ['New'] }) })
    expect(kinds(base, copyOf())).toEqual(['removed Experience · role'])
  })
  it('removed bullets, skill rows, roles and entries are listed and can be put back in place', () => {
    const copy = copyOf((d) => {
      d.experience[0].bullets.splice(0, 1); d.experience.splice(1, 1)
      delete d.skills['Node.js']; d.education = []; d.projects[0].bullets = []
    })
    expect(kinds(BASE, copy)).toEqual([
      'removed Experience · Globex · bullet', 'removed Experience · role', 'removed Education · entry',
      'removed Projects · Ledger · bullet', 'removed Skills · Node.js'])
    restores(copy)
    expect(Object.keys(applyReview(BASE, copy, { declined: { 'skx:Node.js': true } }).skills)).toEqual(['Languages', 'Node.js', 'Cloud'])
  })
  it('reordered bullets are one change, not a rewrite of each', () => {
    const copy = copyOf((d) => { d.experience[0].bullets.reverse() })
    expect(kinds(BASE, copy)).toEqual(['moved Experience · Globex'])
    restores(copy)
  })
  it('education, project, description and added-section edits are listed by field', () => {
    const cert = { id: 'custom:ab12cd34', title: 'Certifications', items: [{ id: 'a', type: 'entry', title: 'CKA', date: '2023', bullets: ['x'] }, { id: 'b', type: 'text', text: 'More' }] }
    const base = copyOf((d) => { d.custom_sections = [cert] })
    const copy = clone(base)
    copy.education[0].years = '2011'; copy.projects[0].description = 'A big ledger'; copy.experience[0].description = 'Cards team'
    copy.custom_sections[0].items[0].date = '2024'; copy.custom_sections[0].items.pop()
    copy.custom_sections.push({ id: 'custom:zz99yy88', title: 'Talks', items: [] })
    expect(kinds(base, copy)).toEqual([
      'modified Experience · Globex · description', 'modified Education · TU Berlin · years', 'modified Projects · Ledger · description',
      'modified Certifications · CKA · date', 'removed Certifications · item', 'added New section'])
    expect(applyReview(base, copy, { declined: all(computeChanges(base, copy)) })).toEqual(base)
  })
  it('skills stored as a list are compared as a whole', () => {
    const base = { skills: ['Go', 'SQL'] }, copy = { skills: { Core: 'Go, SQL, Rust' } }
    const [c] = computeChanges(base, copy)
    expect(c).toMatchObject({ key: 'skills', kind: 'modified' })
    expect(applyReview(base, copy, { declined: { skills: true } }).skills).toEqual(['Go', 'SQL'])
  })
  it('odd data neither throws nor invents changes', () => {
    const odd = { experience: [null, 'x', { bullets: null }], education: 'none', skills: null, custom_sections: [null], _tailor_review: 'x' }
    expect(computeChanges(odd, clone(odd))).toEqual([])
    expect(applyReview(odd, clone(odd), {})).toMatchObject({ education: 'none', skills: null })
  })
})

describe('applyReview', () => {
  it('declining an added skill row removes it, and a name with a dot is reverted', () => {
    const copy = copyOf((d) => { d.skills['Node.js'] = 'Express, Nest'; d.skills.Rust = 'Tokio' })
    expect(computeChanges(BASE, copy).map((c) => c.key)).toEqual(['sk:Node.js', 'sk:Rust'])
    expect(applyReview(BASE, copy, { declined: { 'sk:Rust': true } }).skills).toEqual({ ...BASE.skills, 'Node.js': 'Express, Nest' })
    restores(copy)
  })
  it('declining an added bullet touches only its own role', () => {
    const copy = copyOf((d) => { for (const e of d.experience) e.bullets.push('Mentored two juniors') })
    const [first] = computeChanges(BASE, copy)
    expect(first).toMatchObject({ kind: 'added', where: 'Experience · Globex · new bullet' })
    const d = applyReview(BASE, copy, { declined: { [first.key]: true } })
    expect(d.experience[0].bullets).toEqual(GLOBEX.bullets)
    expect(d.experience[1].bullets).toEqual([...ACME.bullets, 'Mentored two juniors'])
  })
  it('keeps everything when nothing is declined, unknown keys included, and changes neither input', () => {
    const copy = copyOf((d) => { d.summary = 'New'; d._tailor_notes = 'n' })
    const before = clone(copy), base = clone(BASE)
    expect(applyReview(BASE, copy, {})).toEqual(before)
    expect(copy).toEqual(before)
    expect(BASE).toEqual(base)
  })
})

describe('questions and left-out texts', () => {
  const persona = copyOf((d) => {
    d.experience[1].suggested_bullets = ['Did you use Kubernetes at Acme?', 'Unverified: Saved $2M a year']
    d._tailor_review = [{ kind: 'bullet', where: 'Experience · Acme', proposed: 'Cut cost by 40%', kept: 'Built the billing service', reason: '40% is not in the résumé or your notes' }]
  })
  it('are listed for a copy without a base (tailored from the Persona)', () => {
    const changes = computeChanges(null, persona)
    expect(changes.map((c) => c.kind)).toEqual(['suggested', 'suggested', 'unused'])
    expect(changes[2]).toMatchObject({ where: 'Experience · Acme', text: 'Cut cost by 40%', kept: 'Built the billing service', reason: '40% is not in the résumé or your notes' })
    expect(reviewCounts(changes)).toEqual({ changes: 0, questions: 2, unused: 1 })
  })
  it('add nothing by themselves, and are gone when the review is done', () => {
    const d = applyReview(null, persona, {})
    expect(d).toEqual(BASE)
    expect(JSON.stringify(d)).not.toMatch(/Kubernetes|\$2M|40%/)
  })
  it('only the text the user wrote becomes a bullet, in the role it was asked for', () => {
    const d = applyReview(null, persona, { answers: { [suggestionKey(1, 0)]: '  Ran 12 services on Kubernetes ', [suggestionKey(1, 1)]: '   ' } })
    expect(d.experience[0].bullets).toEqual(GLOBEX.bullets)
    expect(d.experience[1].bullets).toEqual([...ACME.bullets, 'Ran 12 services on Kubernetes'])
    expect(d.experience[1]).not.toHaveProperty('suggested_bullets')
    expect(d).not.toHaveProperty('_tailor_review')
  })
  it('an answer follows its role when an earlier role is declined', () => {
    const copy = copyOf((d) => { d.experience.unshift({ company: 'Fake', title: 'CTO', bullets: [] }); d.experience[2].suggested_bullets = ['How big was the team?'] })
    const d = applyReview(BASE, copy, { declined: { experience0: true }, answers: { [suggestionKey(2, 0)]: 'A team of five' } })
    expect(d.experience.map((e) => e.company)).toEqual(['Globex', 'Acme'])
    expect(d.experience[1].bullets.at(-1)).toBe('A team of five')
  })
})

describe('matchEntries', () => {
  const role = (company, title, date, bullets = []) => ({ company, title, date, bullets })
  it('tells two stints under one title apart by date, then by their bullets', () => {
    const base = [role('Acme', 'Engineer', '2020', ['billing']), role('Acme', 'Engineer', '2015', ['search index'])]
    expect([...matchEntries(base, [base[1], base[0]])]).toEqual([[0, 1], [1, 0]])
    expect([...matchEntries(base, [role('Acme', 'Engineer', '', ['search index work'])])]).toEqual([[0, 1]])
  })
  it('falls back to the only role left with the company, and never to the position', () => {
    const base = [role('Acme', 'Engineer', '2020'), role('Globex', 'Lead', '2022')]
    expect([...matchEntries(base, [role('ACME', 'Staff Engineer', '2020')])]).toEqual([[0, 0]])
    expect([...matchEntries(base, [role('Initech', 'Clerk', '2020')])]).toEqual([])
  })
})

it('bulletMarks marks by role, not by place', () => {
  const copy = [clone(ACME), clone(GLOBEX)]
  expect(bulletMarks(BASE.experience, copy)).toEqual([[null, null], [null, null]])
  copy[0].bullets[0] = 'Built the billing platform'; copy[0].bullets.push('Extra thing')
  expect(bulletMarks(BASE.experience, copy)[0]).toEqual([{ kind: 'changed', base: 'Built the billing service' }, null, { kind: 'added' }])
  expect(bulletMarks(null, copy)[0]).toEqual([null, null, null])
})
it('the step names what waits: changes first, then questions, then notes', () => {
  const c = (kind) => ({ kind })
  expect(reviewLabel([c('modified'), c('suggested')])).toBe('Review 1 change')
  expect(reviewLabel([c('suggested'), c('suggested'), c('unused')])).toBe('Answer 2 questions')
  expect(reviewLabel([c('unused')])).toBe('See 1 note')
  expect(reviewSummary([c('moved'), c('suggested'), c('unused')])).toBe('1 change · 1 question · 1 left out')
})
it('wordDiff keeps the common start and end', () => {
  expect(wordDiff('a b c', 'a x c')).toEqual({ before: 'a ', removed: 'b', added: 'x', after: ' c' })
  expect(wordDiff('a', 'a')).toBeNull()
})
