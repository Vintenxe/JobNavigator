// What a posting says about itself, in words: pay as stated, employment type, dates, clearance, and
// which searches found it. Nothing is filled in: a fact the posting does not give reads as not stated.
// Fields: backend/api/routes_jobs.py `_job_to_dict`.

const SYMBOL = { USD: '$' }
const PERIOD = { hour: ['/hour', ' an hour'], day: ['/day', ' a day'], week: ['/week', ' a week'], month: ['/month', ' a month'], year: ['', ' a year'] }
const kilo = (v) => `${Math.round(v / 1000)}K`
const plain = (v) => Number(v).toLocaleString('en-US', { maximumFractionDigits: 2 })

export const ESTIMATE_TITLE = "Estimate from the employer's H-1B filings, not from the posting"

const range = (min, max, one, sep) => {
  if (min != null && max != null) return min === max ? one(min) : `${one(min)}${sep}${one(max)}`
  return min != null ? `from ${one(min)}` : `up to ${one(max)}`
}

// Pay in its own currency and period. Short for a list row ("$120K - $150K", "CAD 45 - 60/hour"),
// `full` for the details ("$120,000 - $150,000 a year").
export function payText(pay, { full = false, sep = ' - ' } = {}) {
  if (!pay || (pay.min == null && pay.max == null)) return ''
  const { min, max, currency, period } = pay
  const short = !full && period === 'year' && [min, max].every((v) => v == null || v >= 1000)
  const sym = SYMBOL[currency] || ''
  const amount = range(min, max, (v) => `${sym}${short ? kilo(v) : plain(v)}`, sep)
  const unit = PERIOD[period] ? PERIOD[period][full ? 1 : 0] : full ? ', period not stated' : ''
  const code = !currency ? '' : sym ? '' : `${currency} `
  return `${code}${amount}${unit}${!currency && full ? ', currency not stated' : ''}`
}

// { text, estimate, unknown, title } for any job row. An estimate always says so.
export function payLabel(job, opts = {}) {
  const stated = payText(job?.pay, opts)
  if (stated) {
    return { text: stated, estimate: false, unknown: false,
      title: job.salary_source === 'levels_fyi' ? `${payText(job.pay, { full: true })}, from Levels.fyi` : `${payText(job.pay, { full: true })}, as posted` }
  }
  const yearly = { min: job?.salary_min || null, max: job?.salary_max || null, currency: 'USD', period: 'year' }
  if (job?.salary_state === 'estimated' && payText(yearly)) {
    return { text: `${payText(yearly, opts)} (estimate)`, estimate: true, unknown: false, title: ESTIMATE_TITLE }
  }
  return { text: 'Pay not stated', estimate: false, unknown: true, title: 'The posting gives no pay' }
}

export const EMPLOYMENT = [
  ['fulltime', 'Full-time'], ['parttime', 'Part-time'], ['contract', 'Contract'],
  ['temporary', 'Temporary'], ['internship', 'Internship'], ['perdiem', 'Per diem'],
]
const EMPLOYMENT_LABEL = Object.fromEntries(EMPLOYMENT)
export const employmentText = (job) => (job?.employment_types || []).map((t) => EMPLOYMENT_LABEL[t] || t).join(', ')

export const CLEARANCE = [
  ['none_required', 'None required'], ['public_trust', 'Public trust'], ['confidential', 'Confidential'],
  ['secret', 'Secret'], ['top_secret', 'Top secret'], ['ts_sci', 'TS/SCI'], ['unspecified', 'Level not named'],
]
const CLEARANCE_LABEL = Object.fromEntries(CLEARANCE)
export const clearanceText = (level) => (level ? CLEARANCE_LABEL[level] || level : '')

// A posting date is often a bare day kept as midnight UTC, so it is read in UTC: in local time it
// would show the day before.
export const dayText = (iso) => {
  const d = iso ? new Date(iso) : null
  return d && !Number.isNaN(d.getTime()) ? d.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' }) : ''
}
// true once the whole closing day is over
export const closingPassed = (iso, now = Date.now()) => {
  const d = iso ? new Date(iso) : null
  if (!d || Number.isNaN(d.getTime())) return false
  return now >= Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate() + 1)
}
export const closesText = (iso, now) => (!dayText(iso) ? '' : closingPassed(iso, now) ? `closing date ${dayText(iso)} has passed` : `closes ${dayText(iso)}`)

// The facts worth one line under the title, only the ones that are known.
export function factLine(job, now) {
  const cap = (s) => s && s[0].toUpperCase() + s.slice(1)
  const level = job?.clearance?.level
  return [
    employmentText(job),
    dayText(job?.posted_at) && `Posted ${dayText(job.posted_at)}`,
    cap(closesText(job?.closes_at, now)),
    level && (level === 'none_required' ? 'No clearance required' : level === 'unspecified' ? 'Clearance mentioned, level not named' : `${clearanceText(level)} clearance`),
    job?.requisition_id && `Requisition ${job.requisition_id}`,
  ].filter(Boolean)
}

/**
 * Who found the job, one entry per search: { key, name, searchId, terms, sources, first, last, times }.
 * `srcLabel` names a board. A search deleted since keeps its terms.
 */
export function foundBy(job, srcLabel = (s) => s) {
  const groups = new Map()
  for (const m of job?.matched_by || []) {
    const deleted = !m.search_id && !m.search_name && m.query
    const key = m.search_id || (deleted ? 'deleted' : `source:${m.source}`)
    const g = groups.get(key) || {
      key, searchId: m.search_id || null,
      name: m.search_name || (m.search_id ? 'Unnamed search' : deleted ? 'A search deleted since' : srcLabel(m.source) || 'Unknown source'),
      terms: [], sources: [], first: null, last: null, times: 0,
    }
    if (m.query && !g.terms.includes(m.query)) g.terms.push(m.query)
    const src = srcLabel(m.source)
    if (src && !g.sources.includes(src)) g.sources.push(src)
    if (m.first_seen_at && (!g.first || m.first_seen_at < g.first)) g.first = m.first_seen_at
    if (m.last_seen_at && (!g.last || m.last_seen_at > g.last)) g.last = m.last_seen_at
    g.times += m.times_seen || 1
    groups.set(key, g)
  }
  return [...groups.values()]
}

// "May repeat “Title”, Boston, requisition R-1": the other job, by what tells the two apart.
export function repeatText(job) {
  const o = job?.possible_copy_of
  if (!o) return ''
  const differ = [o.location && o.location !== job.location && o.location, o.requisition_id && o.requisition_id !== job.requisition_id && `requisition ${o.requisition_id}`]
  return [`“${o.title}”${o.company && o.company !== job.company ? ` at ${o.company}` : ''}`, ...differ].filter(Boolean).join(', ')
}
