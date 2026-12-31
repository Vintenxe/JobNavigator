// How a job's score and its report read on screen: the score's state, how it was made, why it is
// out of date, and each requirement's status. Pure; JobFeed and ScoreReport.jsx draw from it.
// Fields: backend/api/routes_jobs.py `_job_to_dict` (score_state, score_error, score_meta) and the
// report keys of backend/analyzer/scoring_context.py.

export const SCORE_STATES = [
  ['unscored', 'Not scored'], ['scoring', 'Being scored'], ['failed', 'Scoring failed'],
  ['scored', 'Scored'], ['stale', 'Out of date'], ['skipped', 'No text to score'],
]

const hasScores = (job) => Object.values(job?.cv_scores || {}).some((v) => typeof v === 'number')

/** unscored | scoring | failed | scored | stale | skipped; `running` is what this page knows about a run. */
export function scoreState(job, running = false) {
  if (running) return 'scoring'
  const s = job?.score_state
  if (SCORE_STATES.some(([k]) => k === s)) return s
  return hasScores(job) ? 'scored' : 'unscored'   // an older server sends no state
}

const STALE = {
  resume_changed: 'the résumé changed',
  resume_deleted: 'the résumé was deleted',
  context_changed: 'your Persona facts or preferences changed',
  posting_changed: 'the posting changed',
  rubric_changed: 'the scoring instructions changed',
}
/** "the résumé changed and the posting changed since this score": reasons in words, '' for none. */
export function staleText(reasons) {
  const words = (reasons || []).map((r) => STALE[r] || 'something it was based on changed').filter((w, i, a) => a.indexOf(w) === i)
  if (!words.length) return ''
  return `${words.length === 1 ? words[0] : `${words.slice(0, -1).join(', ')} and ${words.at(-1)}`} since this score`
}

const when = (iso) => {
  const d = iso ? new Date(iso) : null
  return d && !Number.isNaN(d.getTime())
    ? d.toLocaleString(undefined, { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : ''
}

/**
 * One résumé's score, explained: { line, notes: [{ tone, text }], stale }.
 * `meta` is score_meta[name] (absent on scores made before it was kept), `hasReport` whether a report is stored.
 */
export function provenance(meta, hasReport) {
  if (!meta) {
    return {
      line: 'Scored before this app kept a record: the model, the date and the depth are unknown.', stale: '',
      notes: hasReport ? [] : [{ tone: 'neutral', text: 'There is no report for this résumé. Rescore at Full depth to get one.' }],
    }
  }
  const made = when(meta.scored_at)
  const line = [
    meta.depth === 'full' ? 'Full score with a report' : 'Light score (a number only)',
    meta.model && `by ${meta.model}`,
    made,
  ].filter(Boolean).join(', ')
  const notes = []
  if (hasReport && !meta.report_current) {
    notes.push({ tone: 'warn', text: 'The report below is from an earlier score, so it may not explain this number. Rescore at Full depth for a matching report.' })
  } else if (!hasReport) {
    notes.push({ tone: 'neutral', text: meta.run_depth === 'full'
      ? 'The report of that run describes the best résumé, not this one. Rescore this résumé alone at Full depth to get its own.'
      : 'A Light score has no report. Rescore at Full depth for the keyword and requirement breakdown.' })
  }
  if (meta.truncated) notes.push({ tone: 'neutral', text: 'The posting was too long to send whole, so parts of it were left out of this score.' })
  if (meta.validation === 'custom') notes.push({ tone: 'neutral', text: 'Made with your own output schema, so the parts are not checked against the total.' })
  return { line, notes, stale: staleText(meta.stale) }
}

// ── requirements ─────────────────────────────────────────────────────────────
// `matched: false` without a status is an older report: it only says that the résumé did not match
// the line, not that the requirement is failed.
export const REQUIREMENT_STATUS = {
  met: { label: 'Met', tone: 'good' },
  partial: { label: 'Partly met', tone: 'warn' },
  not_met: { label: 'Not met', tone: 'bad' },
  not_matched: { label: 'Not matched', tone: 'warn' },
  unverified: { label: 'Not verified', tone: 'neutral' },
}
export function requirementStatus(row) {
  const s = row?.status
  if (s === 'met' || s === 'partial' || s === 'not_met' || s === 'unverified') return s
  if (s != null && s !== '') return 'unverified'
  if (row?.matched === true) return 'met'
  return row?.matched === false ? 'not_matched' : 'unverified'
}
const GAPS = ['partial', 'not_met', 'not_matched']
// A Full schema of the user's own may ask for any report field in another form than a list.
const list = (v) => (Array.isArray(v) ? v : [])

export function requirementCounts(rows) {
  const by = { met: 0, partial: 0, not_met: 0, not_matched: 0, unverified: 0 }
  list(rows).forEach((r) => { by[requirementStatus(r)] += 1 })
  return { ...by, total: list(rows).length, gaps: GAPS.reduce((n, k) => n + by[k], 0) }
}
/** "5 of 9 met · 1 partly met · 2 not met · 1 not verified": the parts add up to the total. */
export const requirementSummary = (c) => [
  `${c.met} of ${c.total} met`,
  ...['partial', 'not_met', 'not_matched', 'unverified'].filter((k) => c[k]).map((k) => `${c[k]} ${REQUIREMENT_STATUS[k].label.toLowerCase()}`),
].join(' · ')

/** The rows one view of the table shows: all | gaps | unverified. */
export const requirementRows = (rows, view) => list(rows).filter((r) => {
  const s = requirementStatus(r)
  return view === 'gaps' ? GAPS.includes(s) : view === 'unverified' ? s === 'unverified' : true
})

const CLASS = { required: 'Required', preferred: 'Preferred', duty: 'Duty' }
/** Required | Preferred | Duty, or '' when the report does not say (`severity` is the older field). */
export const requirementClass = (row) => CLASS[row?.classification] || CLASS[String(row?.severity || '').trim().toLowerCase()] || ''
export const requirementEvidence = (row) => row?.evidence || row?.cv_evidence || row?.cv_match || ''

// ── blockers and lists ───────────────────────────────────────────────────────
const KIND = {
  authorization: 'Work authorization', clearance: 'Clearance', credential: 'Credential', experience: 'Experience',
  pay: 'Pay', employment_type: 'Employment type', location: 'Location',
}
const str = (v) => (typeof v === 'string' ? v.trim() : typeof v === 'number' ? String(v) : '')
const NONE = /^(none|n\/a|nil|null|-)(\s+(found|identified|known|apply))?[.!]?$/i
/** The entries of a list, or a sentence in its place as the one entry unless it only says "none". */
const entries = (v) => (typeof v === 'string' && v.trim() && !NONE.test(v.trim()) ? [v] : list(v))
/** A blocker is a string or { text, evidence, kind }; anything without words is dropped. */
export const blockers = (v) => entries(v).map((b) => (b && typeof b === 'object'
  ? { text: str(b.text), evidence: str(b.evidence), kind: KIND[b.kind] || '' }
  : { text: str(b), evidence: '', kind: '' })).filter((b) => b.text)
export const lines = (v) => entries(v).map((x) => str(x && typeof x === 'object' ? x.text : x)).filter(Boolean)
/** The report's keywords as words: a list, or lists by group ({ tools: [...], methods: [...] }). */
export const keywords = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? Object.values(v).flatMap(lines) : lines(v))

// ── breakdown ────────────────────────────────────────────────────────────────
const STANDARD_PARTS = ['skills', 'experience', 'domain', 'role', 'requirements']
/**
 * [{ label, value, max }]. The five standard parts are out of 20 each. Parts of the user's own
 * schema have a scale only that schema knows, so they come without one (max null): no bar.
 */
export function breakdownRows(breakdown, validation) {
  const rows = Object.entries(breakdown && typeof breakdown === 'object' ? breakdown : {}).filter(([, v]) => typeof v === 'number')
  const standard = validation !== 'custom' && rows.length > 0 && rows.every(([k, v]) => STANDARD_PARTS.includes(k) && v >= 0 && v <= 20)
  return rows.map(([label, value]) => ({ label: label.replace(/_/g, ' '), value, max: standard ? 20 : null }))
}
