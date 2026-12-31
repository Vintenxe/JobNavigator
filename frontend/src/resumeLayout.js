// Which sections a résumé has, in what order, under what heading, and which are hidden.
// The browser's twin of backend/resume_document.py `iter_sections`: both are tested against
// backend/tests/fixtures/resume_layout.json, so the editor lists what the PDF prints.
//
// A document is a Resume's `json_data` or a Persona's `resume_content`. Both keys are optional,
// and one without them has every built-in section, visible, in the built-in order:
//   section_layout:  [{ id, hidden?: true, label? }]
//   custom_sections: [{ id: 'custom:…', title, items: [{ id, type: 'text' | 'bullets' | 'entry', … }] }]
//
// The writers below change the document they are given; call them inside `mutate`, which clones.

// [id (the data key), the editor's name]. The name is also the key the open/closed state is stored under.
export const BUILTIN_SECTIONS = [
  ['summary', 'Summary'], ['experience', 'Experience'], ['skills', 'Skills'],
  ['education', 'Education'], ['projects', 'Projects'], ['publications', 'Publications'],
]
const BUILTIN = Object.fromEntries(BUILTIN_SECTIONS)
const isBuiltin = (id) => Object.prototype.hasOwnProperty.call(BUILTIN, id)
const CUSTOM_ID = /^custom:[a-z0-9]{8,64}$/

// The limits the server enforces; the fields stop there instead of failing the save.
export const MAX_LABEL = 120
export const MAX_CUSTOM_SECTIONS = 30
export const MAX_ITEMS = 200

const list = (v) => (Array.isArray(v) ? v : [])
const text = (v) => (v == null ? '' : String(v))
const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v)

const customById = (data) => {
  const found = new Map()
  for (const s of list(data.custom_sections)) {
    if (isObject(s) && typeof s.id === 'string' && CUSTOM_ID.test(s.id) && !found.has(s.id)) found.set(s.id, s)
  }
  return found
}
const rowsById = (data, custom) => {
  const rows = new Map()
  for (const r of list(data.section_layout)) {
    if (isObject(r) && typeof r.id === 'string' && (isBuiltin(r.id) || custom.has(r.id)) && !rows.has(r.id)) rows.set(r.id, r)
  }
  return rows
}

// Every section in print order, the hidden ones included, without the header (always first):
// { id, kind: 'builtin' | 'custom', name, label, customLabel, hidden }.
// `label` is the heading, `customLabel` the user's own one or '', `name` the built-in name.
export function resolveSections(data) {
  const doc = isObject(data) ? data : {}
  const custom = customById(doc)
  const rows = rowsById(doc, custom)
  for (const id of [...Object.keys(BUILTIN), ...custom.keys()]) if (!rows.has(id)) rows.set(id, {})
  return [...rows].map(([id, row]) => {
    const own = typeof row.label === 'string' ? row.label.trim() : ''
    const section = custom.get(id)
    const name = section ? text(section.title).trim() : BUILTIN[id]
    return { id, kind: section ? 'custom' : 'builtin', name, label: own || name, customLabel: own, hidden: row.hidden === true }
  })
}

// Whether anything about the sections differs from a résumé that never touched them.
export const hasOwnLayout = (data) => resolveSections(data).some((s, i) => (
  s.kind === 'custom' || s.hidden || s.customLabel || s.id !== BUILTIN_SECTIONS[i]?.[0]))
// Built-in sections in the built-in order, then the added ones as they were added.
const legacyOrder = (data) => [...BUILTIN_SECTIONS.map(([id]) => id), ...customById(isObject(data) ? data : {}).keys()]
export const isReordered = (data) => {
  const now = resolveSections(data)
  return legacyOrder(data).some((id, i) => id !== now[i].id)
}

// ── writers ─────────────────────────────────────────────────────────────────
// A row says more than its own section: rows come before sections without one. So every writer
// stores all of them, or hiding Skills would also move it to the top.
function writeRows(d, ids, change = {}) {
  const rows = rowsById(d, customById(d))
  d.section_layout = ids.map((id) => {
    const row = { ...rows.get(id), id, ...change[id] }
    if (row.hidden !== true) delete row.hidden
    if (typeof row.label !== 'string' || !row.label.trim()) delete row.label
    return row
  })
}
const ids = (d) => resolveSections(d).map((s) => s.id)

export function moveSection(d, id, to) {
  const now = ids(d)
  const from = now.indexOf(id)
  if (from < 0 || to < 0 || to >= now.length || to === from) return
  now.splice(to, 0, now.splice(from, 1)[0])
  writeRows(d, now)
}
export const setHidden = (d, id, hidden) => writeRows(d, ids(d), { [id]: { hidden: !!hidden } })

// One line, as the server requires, and no longer than it accepts.
export const cleanLabel = (value) => text(value).replace(/[\u0000-\u001f\u007f]+/g, ' ').slice(0, MAX_LABEL).trim()
// A blank name gives a built-in section its own name back; an added section keeps the one it has.
export function renameSection(d, id, value) {
  const label = cleanLabel(value)
  if (isBuiltin(id)) { writeRows(d, ids(d), { [id]: { label: label === BUILTIN[id] ? '' : label } }); return }
  const section = customById(d).get(id)
  if (!section || !label) return
  section.title = label
  if (rowsById(d, customById(d)).get(id)?.label) writeRows(d, ids(d), { [id]: { label: '' } })
}
// Back to the built-in order. Content, hidden state and names stay; only the order goes.
export function resetOrder(d) {
  if (resolveSections(d).some((s) => s.hidden || s.customLabel)) writeRows(d, legacyOrder(d))
  else delete d.section_layout
}

// ── added sections ──────────────────────────────────────────────────────────
// getRandomValues and not randomUUID: the latter is missing on a plain http:// address, which is
// how many installs are opened.
export function newId() {
  const bytes = new Uint8Array(6)
  if (globalThis.crypto?.getRandomValues) globalThis.crypto.getRandomValues(bytes)
  else for (let i = 0; i < bytes.length; i++) bytes[i] = Math.floor(Math.random() * 256)
  return [...bytes].map((b) => b.toString(16).padStart(2, '0')).join('')
}
export function addCustomSection(d, title, id = `custom:${newId()}`) {
  d.custom_sections = [...list(d.custom_sections), { id, title: cleanLabel(title), items: [] }]
  return id
}
export function removeCustomSection(d, id) {
  d.custom_sections = list(d.custom_sections).filter((s) => s?.id !== id)
  if (!d.custom_sections.length) delete d.custom_sections
  if (d.section_layout) d.section_layout = list(d.section_layout).filter((r) => r?.id !== id)
}
export const customSection = (d, id) => customById(isObject(d) ? d : {}).get(id) || null

export const newItem = (type) => (type === 'text' ? { id: newId(), type, text: '' }
  : type === 'bullets' ? { id: newId(), type, bullets: [''] }
    : { id: newId(), type: 'entry', title: '', subtitle: '', date: '', location: '', description: '', bullets: [] })

// Move one row of a list by one or more places; out of range does nothing.
export function moveItem(rows, from, to) {
  if (!Array.isArray(rows) || from < 0 || to < 0 || from >= rows.length || to >= rows.length) return
  rows.splice(to, 0, rows.splice(from, 1)[0])
}
