// What a tailored copy changed against the résumé it was made from, and what a review does with it.
// Pure: nothing is read or stored here, and neither document is changed.
//
// Employers, projects and added sections are matched by what they are, never by position: after a
// role is moved, comparing by position would put one employer's bullet under another.
import { resolveSections } from './resumeLayout'

const clone = (v) => (v === undefined ? undefined : JSON.parse(JSON.stringify(v)))
const list = (v) => (Array.isArray(v) ? v : [])
const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v)
const text = (v) => (v == null ? '' : Array.isArray(v) ? v.map(text).join(', ') : isObject(v) ? text(v.text) : String(v))
const blank = (v) => !text(v).trim()
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)
const has = (o, k) => Object.prototype.hasOwnProperty.call(o, k)

// ── text ────────────────────────────────────────────────────────────────────
// One changed run between a common start and a common end: { before, removed, added, after }.
export function wordDiff(a = '', b = '') {
  a = a || ''; b = b || ''
  if (a === b) return null
  const aw = a.split(' '), bw = b.split(' ')
  let p = 0
  while (p < aw.length && p < bw.length && aw[p] === bw[p]) p++
  let sa = aw.length, sb = bw.length
  while (sa > p && sb > p && aw[sa - 1] === bw[sb - 1]) { sa--; sb-- }
  const before = aw.slice(0, p).join(' ')
  return {
    before: before ? before + ' ' : '',
    removed: aw.slice(p, sa).join(' '),
    added: bw.slice(p, sb).join(' '),
    after: sa < aw.length ? ' ' + aw.slice(sa).join(' ') : '',
  }
}
const words = (v) => new Set(text(v).toLowerCase().split(/[^\p{L}\p{N}+#]+/u).filter((w) => w.length > 1))
const likeness = (a, b) => {
  let shared = 0
  for (const w of a) if (b.has(w)) shared++
  return shared ? shared / (a.size + b.size - shared) : 0
}

// ── matching ────────────────────────────────────────────────────────────────
// Map of index in `copy` → index in `base`: the most alike texts first (the same place helps when
// both lists are as long), then what is left in order. Blank rows of the copy match nothing.
function pairTexts(base, copy) {
  const bw = base.map(words), cw = copy.map(words)
  const near = base.length === copy.length ? 0.2 : 0
  const scored = []
  copy.forEach((c, j) => base.forEach((b, i) => {
    if (blank(c)) return
    const s = text(c) === text(b) ? 2 : likeness(cw[j], bw[i])
    if (s > 0) scored.push([s + (i === j ? near + 0.001 : 0), j, i])
  }))
  scored.sort((x, y) => y[0] - x[0] || x[1] - y[1] || x[2] - y[2])
  const pairs = new Map(), taken = new Set()
  for (const [, j, i] of scored) if (!pairs.has(j) && !taken.has(i)) { pairs.set(j, i); taken.add(i) }
  const left = base.map((_, i) => i).filter((i) => !taken.has(i))
  copy.forEach((c, j) => { if (!pairs.has(j) && !blank(c) && left.length) pairs.set(j, left.shift()) })
  return pairs
}

const norm = (v) => text(v).toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim()
const roleKey = (e) => [e?.company, e?.title, e?.date || e?.dates].map(norm)
// Map of index in `copy` → index in `base`, by the whole key (company, title and date for a role),
// then by company and title, then by the only entry left with that company, or that title. An entry
// that names nothing has only its place to go by.
export function matchEntries(base, copy, keyOf = roleKey) {
  const bk = base.map(keyOf), ck = copy.map(keyOf)
  const pairs = new Map(), free = new Set(base.map((_, i) => i))
  const take = (j, i) => { pairs.set(j, i); free.delete(i) }
  const named = (k) => k.some((v, n) => v && (n < 2 || k.length < 3))
  const width = ck[0]?.length || 0
  for (let size = width; size >= Math.min(2, width) && size > 0; size--) {
    ck.forEach((k, j) => {
      if (pairs.has(j) || !named(k)) return
      const alike = [...free].filter((i) => bk[i].slice(0, size).join('\n') === k.slice(0, size).join('\n'))
      if (!alike.length) return
      // two stints under one title: the one whose bullets these are
      const own = words(list(copy[j]?.bullets))
      const score = (i) => likeness(own, words(list(base[i]?.bullets))) + (i === j ? 0.001 : 0)
      take(j, alike.reduce((a, i) => (score(i) > score(a) ? i : a)))
    })
  }
  for (const part of [0, 1]) {
    if (width < 2) break
    ck.forEach((k, j) => {
      if (pairs.has(j) || !k[part]) return
      const alike = [...free].filter((i) => bk[i][part] === k[part])
      const rivals = ck.filter((o, n) => !pairs.has(n) && o[part] === k[part])
      if (alike.length === 1 && rivals.length === 1) take(j, alike[0])
    })
  }
  ck.forEach((k, j) => { if (!pairs.has(j) && !named(k) && free.has(j) && !named(bk[j])) take(j, j) })
  return pairs
}

// ── the comparison ──────────────────────────────────────────────────────────
const NAMES = {
  company: 'company', title: 'title', date: 'date', dates: 'date', location: 'location', description: 'description',
  school: 'school', degree: 'degree', years: 'years', name: 'name', url: 'URL', text: 'text', subtitle: 'subtitle',
}
const LISTS = [
  { id: 'experience', one: 'role', key: roleKey, name: (e) => e.company || e.title || 'role', full: (e) => [e.title, e.company].filter(Boolean).join(', ') },
  { id: 'education', one: 'entry', key: (e) => [norm(e?.school), norm(e?.degree)], name: (e) => e.school || e.degree || 'entry', full: (e) => [e.degree, e.school].filter(Boolean).join(', ') },
  { id: 'projects', one: 'project', key: (e) => [norm(e?.name)], name: (e) => e.name || 'project', full: (e) => e.name },
  { id: 'publications', one: 'publication', key: (e) => [norm(e?.title)], name: (e) => e.title || 'publication', full: (e) => e.title },
]

// Walks both documents. Each difference goes to `changes`; the ones `declined` names are taken back
// in `data`, a copy of `copy`. One walk for both, so what a review undoes is what it showed.
//
// A change is { key, section, where, kind, before, removed, added, after }, kind being
//   modified | added | removed | moved     already in the copy; declining takes it back
//   suggested                              a question, `text`; never in the document by itself
//   unused                                 a text the tailoring left out: `text`, `kept`, `reason`
function walk(base, copy, declined = {}) {
  const data = clone(copy)
  const changes = []
  const label = Object.fromEntries(resolveSections(copy).map((s) => [s.id, s.label || 'Section']))
  const undo = (c) => { changes.push({ before: '', removed: '', added: '', after: '', ...c }); return !!declined[c.key] }

  const compareText = (key, section, where, from, to) => {
    const d = wordDiff(text(from), text(to))
    return d ? undo({ key, section, where, kind: 'modified', ...d }) : false
  }

  // Every plain field either side has, so nothing the review does not know about changes unseen.
  const compareFields = (key, section, where, from, target) => {
    const now = clone(target)
    for (const f of new Set([...Object.keys(from), ...Object.keys(now)])) {
      if (['id', 'type', 'bullets', 'suggested_bullets', 'items'].includes(f) || f.startsWith('_')) continue
      if ([from[f], now[f]].some((v) => v !== null && typeof v === 'object')) continue
      if (compareText(`${key}.${f}`, section, `${where} · ${NAMES[f] || f}`, from[f], now[f])) {
        if (has(from, f)) target[f] = from[f]; else delete target[f]
      }
    }
  }

  const compareBullets = (key, section, where, from, target) => {
    const was = list(from), now = list(target.bullets)
    if (same(was, now)) return
    const pairs = pairTexts(was, now)
    let rows = []
    now.forEach((t, j) => {
      const i = pairs.has(j) ? pairs.get(j) : null
      if (i === null) {
        if (!blank(t) && undo({ key: `${key}b${j}`, section, where: `${where} · new bullet`, kind: 'added', added: text(t) })) return
        rows.push({ i, t })
      } else rows.push({ i, t: compareText(`${key}b${j}`, section, `${where} · bullet ${j + 1}`, was[i], t) ? was[i] : t })
    })
    const kept = rows.filter((r) => r.i !== null)
    if (kept.some((r, n) => n && r.i < kept[n - 1].i)
      && undo({ key: `${key}order`, section, where, kind: 'moved', note: 'The bullets are in another order.' })) {
      const sorted = [...kept].sort((a, b) => a.i - b.i)
      rows = rows.map((r) => (r.i === null ? r : sorted.shift()))
    }
    const taken = new Set(pairs.values())
    was.forEach((t, i) => {
      if (taken.has(i) || blank(t)) return
      if (!undo({ key: `${key}x${i}`, section, where: `${where} · bullet`, kind: 'removed', removed: text(t) })) return
      // back after the bullet it used to follow
      let at = 0
      rows.forEach((r, n) => { if (r.i !== null && r.i < i) at = n + 1 })
      rows.splice(at, 0, { i, t })
    })
    target.bullets = rows.map((r) => r.t)
  }

  // A list of entries: matched ones field by field, the others as added or removed.
  const compareEntries = ({ was, now, target, section, key, one, keyOf, name, full }) => {
    const pairs = matchEntries(was, now, keyOf)
    const gone = new Set()
    now.forEach((entry, j) => {
      if (!isObject(entry)) return
      const where = `${label[section]} · ${name(entry)}`
      if (!pairs.has(j)) {
        const shown = full(entry)
        if (shown && undo({ key: `${key}${j}`, section, where: `${label[section]} · new ${one}`, kind: 'added', added: shown })) gone.add(target[j])
        return
      }
      const from = was[pairs.get(j)]
      if (!isObject(from)) return
      compareFields(`${key}${j}`, section, where, from, target[j])
      compareBullets(`${key}${j}`, section, where, from.bullets, target[j])
    })
    const rows = target.map((t, j) => ({ t, i: pairs.has(j) ? pairs.get(j) : null })).filter((r) => !gone.has(r.t))
    const taken = new Set(pairs.values())
    was.forEach((entry, i) => {
      if (taken.has(i) || !isObject(entry) || !full(entry)) return
      if (!undo({ key: `${key}x${i}`, section, where: `${label[section]} · ${one}`, kind: 'removed', removed: full(entry) })) return
      let at = 0
      rows.forEach((r, n) => { if (r.i !== null && r.i < i) at = n + 1 })
      rows.splice(at, 0, { t: clone(entry), i })
    })
    return rows.map((r) => r.t)
  }

  const compareSkills = () => {
    const was = base.skills ?? {}, now = copy.skills ?? {}
    if (same(was, now)) return
    if (!isObject(was) || !isObject(now)) {   // a list in one of them: compared as a whole
      const flat = (s) => (isObject(s) ? Object.entries(s).map(([k, v]) => `${k}: ${text(v)}`).join('; ')
        : list(s).map((r) => (isObject(r) ? `${text(r.category || r.name)}: ${text(r.items)}` : text(r))).join('; '))
      if (compareText('skills', 'skills', label.skills, flat(was), flat(now))) data.skills = clone(was)
      return
    }
    let rows = Object.entries(data.skills || {})
    for (const [cat, value] of Object.entries(now)) {
      const where = `${label.skills} · ${cat}`
      if (!has(was, cat)) {
        if (undo({ key: `sk:${cat}`, section: 'skills', where, kind: 'added', added: text(value) || cat })) rows = rows.filter(([k]) => k !== cat)
      } else if (compareText(`sk:${cat}`, 'skills', where, was[cat], value)) rows = rows.map(([k, v]) => [k, k === cat ? clone(was[cat]) : v])
    }
    Object.keys(was).forEach((cat, i) => {
      if (has(now, cat)) return
      if (undo({ key: `skx:${cat}`, section: 'skills', where: `${label.skills} · ${cat}`, kind: 'removed', removed: text(was[cat]) || cat })) {
        rows.splice(Math.min(i, rows.length), 0, [cat, clone(was[cat])])
      }
    })
    data.skills = Object.fromEntries(rows)
  }

  if (isObject(base)) {
    if (compareText('summary', 'summary', label.summary, base.summary, copy.summary)) data.summary = text(base.summary)
    for (const l of LISTS) {
      const was = list(base[l.id]), now = list(copy[l.id])
      if (same(was, now)) continue
      data[l.id] = compareEntries({ was, now, target: list(data[l.id]), section: l.id, key: l.id, one: l.one, keyOf: l.key, name: l.name, full: l.full })
    }
    compareSkills()

    const was = list(base.custom_sections).filter(isObject), now = list(copy.custom_sections).filter(isObject)
    if (!same(was, now)) {
      const old = new Map(was.map((s) => [s.id, s]))
      let kept = list(data.custom_sections)
      for (const s of now) {
        const from = old.get(s.id), target = kept.find((x) => x?.id === s.id)
        const name = label[s.id] || text(s.title) || 'Section'
        if (!from) {
          if (undo({ key: `cs:${s.id}`, section: s.id, where: 'New section', kind: 'added', added: name })) kept = kept.filter((x) => x !== target)
          continue
        }
        compareFields(`cs:${s.id}`, s.id, name, from, target)
        if (!label[s.id]) label[s.id] = name
        target.items = compareEntries({
          was: list(from.items), now: list(s.items), target: list(target.items), section: s.id, key: `cs:${s.id}:`, one: 'item',
          keyOf: (e) => [text(e?.id)], name: (e) => e.title || 'item', full: (e) => text(e.title) || text(e.text) || list(e.bullets).map(text).filter(Boolean).join('; '),
        })
      }
      was.forEach((s, i) => {
        if (now.some((x) => x.id === s.id)) return
        if (undo({ key: `csx:${s.id}`, section: s.id, where: 'Removed section', kind: 'removed', removed: text(s.title) || 'Section' })) kept.splice(Math.min(i, kept.length), 0, clone(s))
      })
      if (kept.length || has(copy, 'custom_sections')) data.custom_sections = kept
    }
  }

  // These two need no base to compare with, so a copy tailored from the Persona has them too.
  list(copy?.experience).forEach((e, j) => list(e?.suggested_bullets).forEach((s, k) => {
    if (!blank(s)) undo({ key: suggestionKey(j, k), section: 'experience', where: `${label.experience} · ${LISTS[0].name(e)}`, kind: 'suggested', role: j, text: text(s) })
  }))
  list(copy?._tailor_review).forEach((r, n) => {
    if (isObject(r) && !blank(r.proposed)) undo({ key: `left${n}`, section: '', where: text(r.where) || 'Résumé', kind: 'unused', text: text(r.proposed), kept: blank(r.kept) ? '' : text(r.kept), reason: text(r.reason) })
  })
  return { data, changes }
}
export const suggestionKey = (role, k) => `q${role}.${k}`

export const computeChanges = (base, copy) => (isObject(copy) ? walk(base, copy).changes : [])

// The document after a review: declined changes are back to the base text, and an answer the user
// wrote becomes a bullet of its role. The questions and the list of left-out texts are done with.
// The wording of a suggestion is never used: `answers` holds the user's own words, by change key.
export function applyReview(base, copy, { declined = {}, answers = {} } = {}) {
  const roles = list(copy.experience)
  const tagged = { ...copy, experience: roles.map((e, j) => (isObject(e) ? { ...e, _role: j } : e)) }
  const { data } = walk(base, tagged, declined)
  if (!Array.isArray(copy.experience) && !data.experience?.length) { if (has(copy, 'experience')) data.experience = clone(copy.experience); else delete data.experience }
  for (const e of list(data.experience)) {
    if (!isObject(e)) continue
    const own = list(roles[e._role]?.suggested_bullets).map((_, k) => text(answers[suggestionKey(e._role, k)]).trim()).filter(Boolean)
    if (own.length) e.bullets = [...list(e.bullets), ...own]
    delete e._role
    delete e.suggested_bullets
  }
  delete data._tailor_review
  return data
}

// How many of each: what is in the copy already, what waits for an answer, what was left out.
export const reviewCounts = (changes) => ({
  changes: changes.filter((c) => !['suggested', 'unused'].includes(c.kind)).length,
  questions: changes.filter((c) => c.kind === 'suggested').length,
  unused: changes.filter((c) => c.kind === 'unused').length,
})
const plural = (n, one) => `${n} ${one}${n === 1 ? '' : 's'}`
export function reviewLabel(changes) {
  const n = reviewCounts(changes)
  if (n.changes) return `Review ${plural(n.changes, 'change')}`
  if (n.questions) return `Answer ${plural(n.questions, 'question')}`
  return `See ${plural(n.unused, 'note')}`
}
export function reviewSummary(changes) {
  const n = reviewCounts(changes)
  return [n.changes && plural(n.changes, 'change'), n.questions && plural(n.questions, 'question'), n.unused && `${n.unused} left out`]
    .filter(Boolean).join(' · ')
}

// For the editor's inline marks: per role, per bullet, null | { kind: 'added' } | { kind: 'changed', base }.
export function bulletMarks(base, copy) {
  if (!Array.isArray(base)) return list(copy).map((e) => list(e?.bullets).map(() => null))
  const roles = matchEntries(base, list(copy))
  return list(copy).map((e, j) => {
    const was = roles.has(j) ? list(base[roles.get(j)]?.bullets) : []
    const now = list(e?.bullets), pairs = pairTexts(was, now)
    return now.map((t, n) => (!pairs.has(n) ? (blank(t) ? null : { kind: 'added' }) : text(was[pairs.get(n)]) === text(t) ? null : { kind: 'changed', base: was[pairs.get(n)] }))
  })
}
