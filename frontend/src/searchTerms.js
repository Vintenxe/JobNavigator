// The terms of a keyword search: reading typed text, the stored list, and the examples.
// The backend has the same parser and rules (backend/scraper/query_plan.py); both are tested
// against backend/tests/fixtures/search_terms.json, so change them together.

export const MAX_TERMS = 25
export const MAX_TERM_CHARS = 200

// [stored value, label], in the order the backend keeps them in
export const JOB_TYPES = [['fulltime', 'Full-time'], ['contract', 'Contract'], ['parttime', 'Part-time'], ['internship', 'Internship']]
export const jobTypeLabel = (t) => (JOB_TYPES.find(([k]) => k === t) || [t, t])[1]

// Spelled out, not \s: Python and JavaScript disagree about which characters \s covers.
const SPACES = /[ \t\u00a0]+/g
// eslint-disable-next-line no-control-regex
const CONTROL = /[\x00-\x1f\x7f-\x9f]/
const isSpace = (c) => c === ' ' || c === '\t' || c === '\u00a0'

export const cleanTerm = (text) => text.replace(SPACES, ' ').replace(/^ +| +$/g, '')
const keyOf = (term) => term.toLowerCase()
const lengthOf = (term) => [...term].length      // characters, not UTF-16 units

// The comma-separated fields of one line: {start, quoted: the text inside a quoted field, end}.
function fieldsOf(line) {
  const out = []
  let pos = 0
  while (pos <= line.length) {
    let start = pos
    while (start < line.length && isSpace(line[start])) start += 1
    const re = /"((?:[^"]|"")*)"(?!")/y         // "" inside a quoted field is one literal quote
    re.lastIndex = start
    const m = re.exec(line)
    const body = m ? re.lastIndex : start
    let end = line.indexOf(',', body)
    if (end < 0) end = line.length
    out.push({ start, end, quoted: m && !cleanTerm(line.slice(body, end)) ? m[1].replace(/""/g, '"') : null, closed: !!m })
    pos = end + 1
  }
  return out
}

// Typed or pasted text -> its terms. Commas and line breaks separate; "a, b" in double quotes
// keeps its comma. Quotes that do not wrap the whole field stay as typed. Empty fields go.
export function parseTerms(text) {
  const out = []
  for (const line of String(text || '').split(/\r\n|\r|\n/)) {
    for (const f of fieldsOf(line)) {
      const term = cleanTerm(f.quoted ?? line.slice(f.start, f.end))
      if (term) out.push(term)
    }
  }
  return out
}

// Would a comma typed after `text` still belong to the field? (its opening quote is not closed)
export function inOpenQuote(text) {
  const last = fieldsOf(text).pop()
  return text[last.start] === '"' && !last.closed
}

// Terms -> text that parseTerms reads back as the same terms. A term that starts with a quote is
// wrapped too: a quote in a later term could close it.
export const formatTerms = (terms) => terms.map((t) => {
  const back = parseTerms(t)
  return back.length === 1 && back[0] === t && !t.startsWith('"') ? t : `"${t.replace(/"/g, '""')}"`
}).join(', ')

class TermError extends Error {
  constructor(code, message) { super(message); this.code = code }
}

// Why one term cannot be stored, or null.
const refusal = (term) => (CONTROL.test(term) ? 'control' : lengthOf(term) > MAX_TERM_CHARS ? 'too_long' : null)

// Any accepted value -> the stored list [{term, enabled}], or null for "no list, one literal term".
// Repeats merge without regard to case: the first spelling stays, on when any of them was.
export function normalizeTerms(value) {
  if (value == null) return null
  const list = typeof value === 'string' ? parseTerms(value) : value
  if (!Array.isArray(list)) throw new TermError('type', 'Search terms must be a list')
  const out = new Map()
  list.forEach((item, i) => {
    const isObj = item && typeof item === 'object'
    const raw = isObj ? item.term : item
    const enabled = isObj ? (item.enabled ?? true) : true
    if (typeof raw !== 'string' || typeof enabled !== 'boolean') throw new TermError('type', `Search term ${i + 1} must be text, turned on or off`)
    const term = cleanTerm(raw)
    if (!term) throw new TermError('empty', `Search term ${i + 1} is empty`)
    const why = refusal(term)
    if (why === 'control') throw new TermError(why, `Search term ${i + 1} has a line break or a control character`)
    if (why) throw new TermError(why, `Search term ${i + 1} is longer than ${MAX_TERM_CHARS} characters`)
    const known = out.get(keyOf(term))
    if (known) known.enabled = known.enabled || enabled
    else out.set(keyOf(term), { term, enabled })
  })
  if (out.size > MAX_TERMS) throw new TermError('too_many', `A search takes at most ${MAX_TERMS} terms, not ${out.size}`)
  return out.size ? [...out.values()] : null
}

const plural = (n, one, many) => (n === 1 ? one : many)

// Add typed text to a list. What cannot be added comes back as `rest`, so the box keeps it.
// {terms, rest, note, bad}: `note` says what happened in one or two sentences.
export function addTyped(terms, text) {
  const next = terms.map((t) => ({ ...t }))
  const added = []; const again = []; const turnedOn = []; const long = []; const odd = []; const over = []
  for (const term of parseTerms(text)) {
    const known = next.find((t) => keyOf(cleanTerm(t.term)) === keyOf(term))
    const why = refusal(term)
    if (known) { (known.enabled ? again : turnedOn).push(known.term); known.enabled = true }
    else if (why) (why === 'control' ? odd : long).push(term)
    else if (next.length >= MAX_TERMS) over.push(term)
    else { next.push({ term, enabled: true }); added.push(term) }
  }
  const said = []
  if (added.length) said.push(added.length === 1 ? `Added “${added[0]}”.` : `Added ${added.length} terms.`)
  if (turnedOn.length) said.push(turnedOn.length === 1 ? `“${turnedOn[0]}” was in the list and is on again.` : `${turnedOn.length} were in the list and are on again.`)
  if (again.length) said.push(again.length === 1 ? `“${again[0]}” is already in the list.` : `${again.length} were already in the list.`)
  if (long.length) said.push(`${long.length} ${plural(long.length, 'term is', 'terms are')} longer than ${MAX_TERM_CHARS} characters. Shorten and add again.`)
  if (odd.length) said.push(`${odd.length} ${plural(odd.length, 'term has', 'terms have')} characters that cannot be searched. Type ${plural(odd.length, 'it', 'them')} again.`)
  if (over.length) said.push(`A search takes at most ${MAX_TERMS} terms, so ${over.length} ${plural(over.length, 'was', 'were')} not added. Remove a term first, or make a second search.`)
  const rest = [...long, ...odd, ...over]
  return { terms: next, rest: formatTerms(rest), note: said.join(' '), bad: rest.length > 0 }
}

// Starting points for a new search. Public, generic job titles; nothing is saved or run until
// the user creates the search, and it is then created paused.
export const EXAMPLES = [
  { key: 'cleared', label: 'Cleared roles', hint: 'postings that ask for a security clearance',
    terms: ['cleared systems engineer', 'cleared network engineer', 'cleared cybersecurity analyst', 'TS/SCI systems administrator', 'public trust IT specialist'], job_types: ['fulltime'] },
  { key: 'core', label: 'Core technical', hint: 'infrastructure, cloud and security',
    terms: ['systems administrator', 'network engineer', 'cloud engineer', 'DevOps engineer', 'cybersecurity analyst'], job_types: ['fulltime'] },
  { key: 'career', label: 'Career-building', hint: 'first and next-step roles',
    terms: ['help desk technician', 'junior systems administrator', 'associate network engineer', 'NOC technician', 'SOC analyst'], job_types: ['fulltime'] },
  { key: 'contract', label: 'Contract', hint: 'contract work only',
    terms: ['systems administrator', 'network engineer', 'project manager', 'technical consultant'], job_types: ['contract'] },
]
