// The Feed's filters as data: what is stored, what is sent to /api/jobs and /api/jobs/facets, and
// which jobs with an unknown value a filter leaves out, so the screen can say so.
import { linkKindParam } from './linkKinds'
import { CLEARANCE, EMPLOYMENT } from './jobFacts'
import { SCORE_STATES } from './scoreView'

export const FILTER_DEFAULTS = {
  status: ['new'], company: [], source: [], h1b_verdict: [], location: [], arrangement: [], link_kind: [], open_state: [],
  min_score: '', min_salary: '', max_salary: '',
  // pay: what is known about it, and whether a pay range keeps the jobs that have no yearly US figure
  salary_state: [], keep_unknown_pay: false,
  employment_type: [], clearance: [],
  posted_within: '', posted_unknown: false,   // days, and whether jobs without a posting date stay
  score_state: [],
  found_by: [],                               // search ids, or `none`: any find counts, not only the first
  repeats: '',                                // '' | 'only' | 'hide': jobs that may repeat another one
}

export const SALARY_STATES = [['posted', 'Stated'], ['estimated', 'Estimate from H-1B filings'], ['unknown', 'Not stated']]
export const POSTED_BANDS = [['1', 'Last 24 hours'], ['3', 'Last 3 days'], ['7', 'Last 7 days'], ['14', 'Last 14 days'], ['30', 'Last 30 days']]
export const REPEATS = [['only', 'Only possible repeats'], ['hide', 'Hide possible repeats']]

const ids = (rows) => rows.map(([k]) => k)
const ALLOWED = {
  salary_state: ids(SALARY_STATES), employment_type: [...ids(EMPLOYMENT), 'unknown'],
  clearance: [...ids(CLEARANCE), 'any', 'unknown'], score_state: ids(SCORE_STATES),
}
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

/** Stored filters with every key present. A value the server would refuse is dropped, since one bad
 *  value would turn the whole list into an error. */
export function cleanFilters(raw) {
  const f = { ...FILTER_DEFAULTS }
  if (!raw || typeof raw !== 'object') return f
  for (const [k, dflt] of Object.entries(FILTER_DEFAULTS)) {
    const v = raw[k]
    if (Array.isArray(dflt)) {
      if (Array.isArray(v)) f[k] = v.filter((x) => typeof x === 'string' && (!ALLOWED[k] || ALLOWED[k].includes(x)))
    } else if (typeof dflt === 'boolean') f[k] = v === true
    else if (typeof v === 'string' || typeof v === 'number') f[k] = String(v)
  }
  f.found_by = f.found_by.filter((x) => x === 'none' || UUID.test(x))
  if (!ids(POSTED_BANDS).includes(f.posted_within)) f.posted_within = ''
  if (!ids(REPEATS).includes(f.repeats)) f.repeats = ''
  return f
}

/** The query the list and the filter menus share. The default view is New (FILTER_DEFAULTS); no
 *  status picked means every status. */
export function filterParams(f, { title = '', searchId = '' } = {}) {
  const p = {}
  const list = (key, param = key) => { if (f[key].length) p[param] = f[key].join(',') }
  list('status'); list('company'); list('source'); list('h1b_verdict'); list('location'); list('arrangement')
  if (f.link_kind.length) p.link_kind = linkKindParam(f.link_kind)
  if (f.open_state.length === 1) p.open_state = f.open_state[0]   // both = no filter
  if (f.min_score !== '') p.min_score = f.min_score
  if (f.min_salary) p.min_salary = Number(f.min_salary) * 1000
  if (f.max_salary) p.max_salary = Number(f.max_salary) * 1000
  if ((f.min_salary || f.max_salary) && f.keep_unknown_pay) p.include_unknown_salary = true
  list('salary_state'); list('employment_type'); list('clearance'); list('score_state')
  if (f.posted_within) p.posted_within = `${f.posted_within}${f.posted_unknown ? ',unknown' : ''}`
  list('found_by', 'matched_search')
  if (f.repeats) p.possible_copy = f.repeats === 'only'
  if (title) p.title_search = title
  if (searchId) p.search_id = searchId
  return p
}

const FILTER_KEYS = Object.keys(FILTER_DEFAULTS).filter((k) => !['status', 'keep_unknown_pay', 'posted_unknown'].includes(k))
const isSet = (v) => (Array.isArray(v) ? v.length > 0 : v !== '' && v !== false)
/** true when nothing but the status narrows the list */
export const onlyStatus = (f) => !FILTER_KEYS.some((k) => isSet(f[k]))
/** how many of the filters behind "More" are on */
export const MORE_KEYS = ['employment_type', 'clearance', 'posted_within', 'found_by', 'repeats']
export const moreCount = (f) => MORE_KEYS.filter((k) => isSet(f[k])).length

const same = (a, b) => JSON.stringify(Array.isArray(a) ? [...a].sort() : a) === JSON.stringify(Array.isArray(b) ? [...b].sort() : b)
export const sameFilters = (a, b) => Object.keys(FILTER_DEFAULTS).every((k) => same(a[k], b[k]))

/**
 * What the active filters leave out only because a job does not say: [{ key, text, patch }], where
 * `patch` brings those jobs back. `counts` are the facet counts, each with its own filter lifted, so
 * the unknown ones there are exactly the ones hidden. The pay range has no such count.
 */
export function hiddenUnknowns(f, counts = {}) {
  const out = []
  const jobs = (n) => `${n} job${n === 1 ? '' : 's'}`
  const picked = (key, n, text) => {
    if (f[key].length && !f[key].includes('unknown') && n > 0) out.push({ key, text: `${jobs(n)} ${text}`, patch: { [key]: [...f[key], 'unknown'] } })
  }
  if ((f.min_salary || f.max_salary) && !f.keep_unknown_pay) {
    out.push({ key: 'pay', text: 'jobs without a yearly US pay figure', patch: { keep_unknown_pay: true } })
  }
  picked('salary_state', counts.salary_state, 'without stated pay')
  picked('arrangement', counts.arrangement, 'that do not say remote, hybrid or on-site')
  picked('employment_type', counts.employment_type, 'without a stated employment type')
  picked('clearance', counts.clearance, 'that do not mention a clearance')
  if (f.posted_within && !f.posted_unknown && counts.posted > 0) {
    out.push({ key: 'posted', text: `${jobs(counts.posted)} without a posting date`, patch: { posted_unknown: true } })
  }
  return out
}
