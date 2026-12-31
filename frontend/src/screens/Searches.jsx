import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import api from '../api'
import { track } from '../telemetry'
import { useToasts, ToastStack } from '../Toast'
import ConfirmDialog from '../ConfirmDialog'
import CopyFrom from '../CopyFrom'
import { useSettled, useWarm, NBSP, DASH } from '../hooks'
import { webLink } from '../linkKinds'
import { Button, Card, Check, CopyGlyph, Dot, FlaskGlyph, FooterRow, HeaderRow, Heading, Helper, IconButton, Input, Label, Link, Menu, MenuItem, ModalPanel, Notice, PageTitle, Pill, Rule, SectionHead, Segmented, Select, Spinner, TableHead, Tag, VisuallyHidden, kb } from '../ui'
import { BLOCKED_BADGE, MODE_BLOCKS, MODE_TERMS, SOURCE_BLOCKS } from '../sourceBlocks'
import { useApifyBoards, boardLabel, testCost, usd } from '../apifyBoards'
import { MODE_OPTIONS, defaultSources, isExtensionMode, isTestable, modeBadge, needsKey, needsQuery, needsTerm } from '../searchModes'
import { USAJOBS_NOTE, UsajobsChoices, usajobsBits, usajobsCells, usajobsDraft, usajobsError, usajobsPayload } from './usajobs'
import { EXAMPLES, JOB_TYPES, addTyped, formatTerms, jobTypeLabel, normalizeTerms } from '../searchTerms'
import { whenShort } from '../time'
import { ResumeChips, selectedNames, toggled } from './ResumePicker'
import TermsEditor from './TermsEditor'
import { QueryNotes, QueryTable, TotalsLine, hasTrouble, localTimes, notAsked, refusalText } from './QueryBreakdown'
import '../theme.css'

// ── helpers ──────────────────────────────────────────────────────────────────
const ago = (iso) => {
  if (!iso) return 'never'
  const m = Math.floor((Date.now() - new Date(iso).getTime()) / 60000)
  if (m < 1) return 'just now'
  if (m < 60) return `${m}m ago`
  const h = Math.floor(m / 60)
  if (h < 24) return `${h}h ago`
  return `${Math.floor(h / 24)}d ago`
}
const until = (iso) => {
  if (!iso) return null
  const m = Math.round((new Date(iso).getTime() - Date.now()) / 60000)
  if (m <= 0) return 'due now'
  if (m < 60) return `${m}m`
  const h = Math.floor(m / 60)
  if (h < 24) return `${h}h ${m % 60}m`
  return `${Math.floor(h / 24)}d ${h % 24}h`
}
const short = (u, n = 52) => {
  const s = (u || '').replace(/^https?:\/\//, '')
  return s.length > n ? s.slice(0, n) + '…' : s
}
// FastAPI sends `detail` as a string for HTTPException but as an ARRAY of
// {loc,msg,type} objects for a 422 — stringifying that array gives the user
// "[object Object]", so unpack it here.
const errText = (e, fallback) => {
  const d = e?.response?.data?.detail
  if (typeof d === 'string' && d) return d
  if (Array.isArray(d) && d.length) return d.map((x) => x?.msg || JSON.stringify(x)).join('; ')
  return fallback
}

// Labels, badges, the Mode list and which modes are built in, testable or need a query
// come from src/searchModes.js (the backend's table is backend/scraper/search_modes.py).

// /monitor/active carries every background job; only POST /searches/{id}/run
// tags its run with job_type 'search_run' (routes_searches.py) — filter on that.
const isSearchRun = (r) => r?.job_type === 'search_run'
const isExt = isExtensionMode
// Keyword sources have no account-based "recommended" feed, so a term or a pre-filtered URL is
// what there is to search for. Run/Test are blocked until one is set, rather than launching a
// run that quietly finds nothing.
const configError = (s) => {
  const term = `${s.search_term || ''}`.trim()
  if (needsTerm(s.search_mode) && !term) return 'Add a search term before running'
  if ((s.search_terms || []).length && !s.search_terms.some((t) => t.enabled)) return 'Every term is off. Turn one on before running'
  if (needsQuery(s.search_mode) && !(term || `${s.direct_url || ''}`.trim())) return 'Add a search term or a URL before running'
  if (s.search_mode === 'usajobs') return usajobsError(s)
  return null
}

// A Test run is invisible to the run monitor: `POST /searches/{id}/test` runs the
// keyword modes inline and the slow ones through a bare asyncio task into a
// module-level dict, so `GET /monitor/active` is empty for the whole preview and
// a reload lost both the spinner and the result while the backend was still
// finishing (R4-T2A-07). Registering the run with `job_monitor` is the better fix
// and belongs on the backend; this is the frontend half — park the run in
// sessionStorage keyed by the search, so a refresh picks it back up. One record:
// only one Test may be in flight at a time.
const TEST_KEY = 'jobnavigator_v2_searchtest'
const TEST_TTL = 16 * 60 * 1000     // the poller's own 8-minute ceiling, doubled
const readTestRec = () => {
  try {
    const v = JSON.parse(sessionStorage.getItem(TEST_KEY) || 'null')
    return v && typeof v === 'object' && Date.now() - (v.at || 0) < TEST_TTL ? v : null
  } catch { return null }
}
const writeTestRec = (v) => {
  try { if (v) sessionStorage.setItem(TEST_KEY, JSON.stringify({ ...v, at: Date.now() })); else sessionStorage.removeItem(TEST_KEY) } catch { /* private mode / quota: the run just won't survive a reload */ }
}

// `dots` is a COUNT, not a glyph string — Segmented draws that many accent Dots
// before the label; 0 must draw nothing, not an empty span (that shifts centering).
const DEPTHS = [
  { id: 'off', label: 'Off', dots: 0, hint: 'New results arrive unscored — score them by hand from the feed' },
  { id: 'light', label: 'Light', dots: 1, hint: 'Score only. Low cost.' },
  { id: 'full', label: 'Full', dots: 2, hint: 'Score plus the full report with keywords and requirements' },
]
const SOURCES = [['linkedin', 'LinkedIn'], ['indeed', 'Indeed'], ['zip_recruiter', 'ZipRecruiter'], ['google', 'Google Jobs'], ['direct', 'Direct (Playwright)']]
const COLLECTIONS = [['recommended', 'Recommended'], ['top-applicant', 'Top Applicant']]
// backend/scraper/search_modes.py CREATIVE_BOARDS, same order
const CREATIVE_BOARDS = [['behance', 'Behance'], ['hollylist', 'Hollylist'], ['wanacreate', 'Wana Create'], ['dribbble', 'Dribbble'], ['artstation', 'ArtStation'], ['workwithindies', 'Work With Indies']]
const creativeLabel = (k) => (CREATIVE_BOARDS.find(([id]) => id === k) || [k, k])[1]

// note banners reuse the mode-badge palettes (sm-levels green / sm-jobright teal)
const noteFor = (mode) => {
  if (mode === 'keyword') return ['Listings link to the board (LinkedIn, Indeed, ZipRecruiter, Google), not to the company’s own page. The same job found later by a company scrape or the extension is only recognised as a duplicate when company and title match exactly.', 'sm-keyword']
  if (mode === 'levels_fyi') return ['Set your filters on levels.fyi and paste the URL here. The URL contains location, job family, salary and date filters.', 'sm-levels']
  if (mode === 'jobright') return ['Recommendations from your Jobright.ai account. Enter a search term to search instead. Credentials are in Settings › Accounts.', 'sm-jobright']
  if (mode === 'apify') return ['Runs Apify actors with the API key from Settings › Apify. Apify bills your account for each result: Results wanted (at most 200) caps every board on every run, each run carries a spend cap and stops after 15 minutes, and Test fetches 20 jobs per board at most. A new Apify search starts paused: check the boards, then press Paused to resume it.', 'sm-apify']
  if (mode === 'caribbeanjobs') return ['Set the filters on caribbeanjobs.com and paste the search URL, or enter a term. The description of each result is read from its own page; Test reads at most 20 of those pages. A salary in a local currency is kept as text in the description, not as a number.', 'sm-caribbeanjobs']
  if (mode === 'trulyremote') return ['Reads TrulyRemoteWork.com’s full corpus of worldwide-remote roles. Every listing is remote with no location restriction, so you narrow it with the title and company filters below. Each new job’s description is read from its own page; Test reads at most 20 of those pages.', 'sm-trulyremote']
  if (mode === 'creative') return ['Reads the job APIs and feeds of Behance, Hollylist, Wana Create, Dribbble, ArtStation and Work With Indies directly: no login and no Apify key. Remote applies on every board: where a board cannot filter it, the jobs that the posting calls on-site or hybrid are dropped. Location (a city name) applies on Hollylist, Wana Create, Dribbble, ArtStation and Work With Indies (remote jobs stay); Behance ignores it. On Remote searches, Country drops the Behance jobs that are not open to that country. Hollylist members-only offers are skipped, and a salary is stored as a number only in US dollars per year. Test reads at most 20 job pages.', 'sm-creative']
  if (mode === 'himalayas') return ['Reads the public API of himalayas.app: no login and no key. Every job is remote, so there is no Remote or Location. Country keeps the jobs open to that country, worldwide jobs included. A salary is stored as a number only in US dollars per year.', 'sm-himalayas']
  if (mode === 'eluta') return ['Reads Canadian jobs from employer career sites through the RSS search of eluta.ca: no login and no key. Location is a city with a 50 km radius; empty means all of Canada. Eluta has no remote filter. It allows 10 RSS checks a day from one address, so give each search a run interval of 1440 minutes. One run reads one feed page and at most 6 job pages; the other new jobs wait for the next run.', 'sm-eluta']
  if (mode === 'remote_rocketship') return ['Set the filters on Remote Rocketship (job title, location, minimum salary, remote / hybrid / on-site, visa, industries to exclude, hide ghost jobs) and paste the link of the results page. Every job links to the employer’s own posting (Workday, Greenhouse, Ashby, ...), and its text is read from there: at most 150 new jobs a run, the rest on the next run. The site has no date filter: keep its newest-first order and set Hours old, and the listing stops at the first page older than that.', 'sm-rocketship']
  if (mode === 'hiring_cafe') return ['Set the filters on hiring.cafe (search, places, date posted, seniority, pay) and paste the link of the results page. Every job links to the employer’s own posting (Workday, Greenhouse, Ashby, ...), and its text is read: at most 150 new jobs a run, the rest on the next run. For several titles use hiring.cafe’s Job title box with quotes and OR ("product manager" OR "program manager"); the main search box takes | instead and matches loosely. Use one of hiring.cafe’s own Date posted choices; Hours old filters again on the posting date.', 'sm-hiringcafe']
  if (mode === 'usajobs') return [USAJOBS_NOTE, 'sm-usajobs']
  if (mode === 'extension') return ['Jobs come from the “Save to Job Feed” button on any website. The filters and auto-score depth below apply to each job as it is saved.', 'sm-levels']
  if (mode === 'linkedin_extension') return ['Jobs are captured while you browse linkedin.com/jobs/collections pages. The filters below are applied on import.', 'sm-levels']
  return null
}

// share of the search's jobs (last 90 days) with a direct link to the employer; said from five jobs on
const directRate = (s) => {
  const r = s.direct_rate
  return r && r.total >= 5 ? ` · ${Math.round((100 * r.direct) / r.total)}% direct links` : ''
}

const isPaid = (s) => s.search_mode === 'apify'      // billed per run

// More than one term or employment type: a run asks several questions and reports on each.
const isGroup = (s) => s.search_mode === 'keyword' && ((s.search_terms || []).length > 1 || (s.job_types || []).length > 1)
const groupTerms = (s) => s.search_terms || (s.search_term ? [{ term: s.search_term, enabled: true }] : [])

// A board that refused a request is left alone for a while (backend/scraper/_shared/cooldown.py).
const cooldownText = (c) => `${c.label || c.source} is skipped until ${whenShort(new Date(c.until))} (${until(c.until)}) after ${refusalText(c.reason) || 'a refusal'}`

// one-line summary of what this search does; `boards` names the Apify boards
const summaryOf = (s, boards = []) => {
  const last = s.last_run_at ? ` · last run ${ago(s.last_run_at)}${s.last_run_stopped ? ', stopped' : ''}` : ''
  const m = s.search_mode
  if (m === 'linkedin_extension') return 'Passive capture on linkedin.com/jobs/collections/* · title filters apply on import'
  if (m === 'extension') return 'Manual “Save to Job Feed” button on any website'
  if (isGroup(s)) {
    const terms = groupTerms(s)
    const on = terms.filter((t) => t.enabled).length
    const t = (s.last_query_breakdown || {}).totals
    return [
      terms.length > 1 ? `${terms.length} terms${on < terms.length ? ` (${on} on)` : ''}` : terms[0] && `“${terms[0].term}”`,
      (s.job_types || []).length > 1 && s.job_types.map(jobTypeLabel).join(', '),
      s.location, (s.sources || []).join(', '),
    ].filter(Boolean).join(' · ') + last + (t && last ? `: ${t.fetched} fetched, ${t.new} new` : '')
  }
  if (m === 'keyword') {
    const bits = []
    if (s.search_term) bits.push(`“${s.search_term}”`)
    if (s.location) bits.push(s.location)
    if ((s.sources || []).length) bits.push((s.sources || []).join(', '))
    return bits.join(' · ') + last
  }
  if (m === 'levels_fyi') return `${s.direct_url ? short(s.direct_url) : 'No levels.fyi URL yet'} · ${s.max_pages || 50} pages${last}`
  if (m === 'linkedin_personal') return `Collections: ${((s.sources || []).length ? s.sources : ['recommended', 'top-applicant']).join(', ')} · credentials in Settings${last}`
  if (m === 'jobright') {
    const bits = [s.search_term ? `“${s.search_term}”` : 'AI recommendations', `max ${s.results_wanted || 100}`]
    if (s.require_salary) bits.push('require salary')
    return bits.join(' · ') + last
  }
  if (m === 'freehire') {
    const bits = []
    if (s.search_term) bits.push(`“${s.search_term}”`)
    if (s.direct_url) bits.push(short(s.direct_url))
    return (bits.join(' · ') || 'freehire.me') + last
  }
  if (m === 'apify') {
    const bits = [`“${s.search_term || ''}”`]
    if (s.location) bits.push(s.location)
    bits.push((s.sources || []).map((k) => boardLabel(boards, k)).join(', ') || 'no board')
    return bits.join(' · ') + last
  }
  if (m === 'caribbeanjobs') {
    const bits = []
    if (s.search_term) bits.push(`“${s.search_term}”`)
    if (s.direct_url) bits.push(short(s.direct_url))
    return (bits.join(' · ') || 'caribbeanjobs.com') + last
  }
  if (m === 'trulyremote') return `Worldwide remote · max ${s.results_wanted || 100} new${last}`
  if (m === 'creative') {
    const bits = [`“${s.search_term || ''}”`]
    if (s.location) bits.push(s.location)
    bits.push((s.sources || []).map(creativeLabel).join(', ') || 'no board')
    return bits.join(' · ') + last
  }
  if (m === 'himalayas') return `“${s.search_term || ''}” · Remote${s.country ? ` · ${s.country}` : ''}${last}`
  if (m === 'eluta') return `“${s.search_term || ''}” · ${s.location || 'Canada'}${last}`
  if (m === 'remote_rocketship') return `${s.direct_url ? 'Remote Rocketship search' : 'No Remote Rocketship link yet'} · max ${s.results_wanted || 50}${s.hours_old ? ` · ${s.hours_old} h` : ''}${s.require_salary ? ' · require salary' : ''}${last}`
  if (m === 'hiring_cafe') return `${s.direct_url ? 'hiring.cafe search' : 'No hiring.cafe link yet'} · max ${s.results_wanted || 50}${s.require_salary ? ' · require salary' : ''}${last}`
  if (m === 'usajobs') return [s.search_term && `“${s.search_term}”`, s.location, ...usajobsBits(s.source_options)].filter(Boolean).join(' · ') + ` · max ${s.results_wanted || 50}${last}`
  return `${short(s.direct_url) || 'no URL'}${last}`
}

// Matches backend/countries.py DEFAULT_COUNTRY — jobspy's own alias for the US.
const DEFAULT_COUNTRY = 'usa'

const draftOf = (s) => ({
  name: s.name || '', search_mode: s.search_mode || 'keyword',
  search_term: s.search_term || '', direct_url: s.direct_url || '',
  // A keyword search edits `terms`. `terms_listed` / `types_listed`: the row holds a list, not
  // one literal value; an untouched row of the other kind is saved back as it was.
  terms: (s.search_terms || []).length ? s.search_terms.map((t) => ({ ...t })) : s.search_term ? [{ term: s.search_term, enabled: true }] : [],
  terms_listed: (s.search_terms || []).length > 0, term_text: '', term_note: null,
  legacy_term: (s.search_terms || []).length ? null : s.search_term || null,
  job_types: (s.job_types || []).length ? [...s.job_types] : [s.job_type || 'fulltime'],
  types_listed: (s.job_types || []).length > 0,
  group_budget: s.group_budget ?? '', category: s.category || '', priority: s.priority ?? '',
  location: s.location || '', country: s.country || DEFAULT_COUNTRY,
  is_remote: s.is_remote === true ? 'true' : s.is_remote === false ? 'false' : '',
  job_type: s.job_type || 'fulltime', hours_old: s.hours_old ?? 24, results_wanted: s.results_wanted ?? 50,
  max_pages: s.max_pages ?? 50, min_fit_score: s.min_fit_score ?? 0, require_salary: !!s.require_salary,
  sources: [...(s.sources || [])],
  source_options: usajobsDraft(s.source_options),
  title_include_keywords: (s.title_include_keywords || []).join(', '),
  title_exclude_keywords: (s.title_exclude_keywords || []).join(', '),
  company_filter: (s.company_filter || []).join(', '),
  company_exclude: (s.company_exclude || []).join(', '),
  exclude_active_companies: !!s.exclude_active_companies,
  auto_scoring_depth: s.auto_scoring_depth || 'off', selected_resume_ids: [...(s.selected_resume_ids || [])],
  run_interval_minutes: s.run_interval_minutes ?? 0,
})
// New search opens on Light, matching the Add-company modal — keeps the one
// control that spends money per scraped job consistent across creation flows.
const NEW_DRAFT = draftOf({ sources: defaultSources('keyword'), auto_scoring_depth: 'light' })

// Numeric bounds live in one place so an input's min/max and the payload clamp
// can't drift apart.
const BOUNDS = {
  hours_old: [0, 720],
  results_wanted: [1, 500],
  results_wanted_jobright: [20, 500],
  results_wanted_apify: [1, 200],   // backend/scraper/sources/apify.py MAX_RESULTS (per board)
  max_pages: [1, 50],
  min_fit_score: [0, 100],
  run_interval_minutes: [0, 10080],
  group_budget: [1, 5000],          // backend/scraper/query_plan.py MAX_GROUP_BUDGET
  priority: [0, 999],               // backend/scraper/query_plan.py MAX_PRIORITY
}

// The terms as a stored list, or null for one literal term (or none).
const termList = (d) => (d.terms.length && (d.terms_listed || d.terms.length > 1 || !d.terms[0].enabled) ? d.terms : null)

// The draft as it is saved: text still in the terms box counts as typed terms. `error` says why
// it cannot be saved; the text then stays in the box.
const settleDraft = (d) => {
  if (d.search_mode !== 'keyword') return { d }
  let next = d
  if (d.term_text.trim()) {
    const r = addTyped(d.terms, d.term_text)
    next = { ...d, terms: r.terms, term_text: r.rest, term_note: r.bad ? { text: r.note, bad: true } : null }
    if (r.bad) return { d: next, error: r.note }
  }
  try { normalizeTerms(termList(next)) } catch (e) { return { d: next, error: e.message } }
  return { d: next }
}

const toPayload = (d) => {
  const list = (v) => (v || '').split(',').map((x) => x.trim()).filter(Boolean)
  // `parseInt(x) || fallback` turned an explicit 0 into 24 / 50 — a cleared field
  // goes out as null instead; the backend falls back to the column default.
  const num = (v) => { const n = parseInt(v, 10); return Number.isNaN(n) ? null : n }
  // Clamp to the bounds the inputs declare — a label like "20–500" enforces
  // nothing on its own; a cleared field still goes out as null.
  const clamp = (v, key) => { const n = num(v); if (n == null) return null; const [lo, hi] = BOUNDS[key]; return Math.min(hi, Math.max(lo, n)) }
  const rwKey = d.search_mode === 'jobright' ? 'results_wanted_jobright' : d.search_mode === 'apify' ? 'results_wanted_apify' : 'results_wanted'
  const p = {
    name: d.name, search_mode: d.search_mode,
    search_term: d.search_term || null, direct_url: d.direct_url || null,
    is_remote: d.is_remote === 'true' ? true : d.is_remote === 'false' ? false : null,
    job_type: d.job_type, hours_old: clamp(d.hours_old, 'hours_old'),
    results_wanted: clamp(d.results_wanted, rwKey),
    max_pages: clamp(d.max_pages, 'max_pages') ?? 50, min_fit_score: clamp(d.min_fit_score, 'min_fit_score') ?? 0,
    require_salary: !!d.require_salary, sources: d.sources,
    title_include_keywords: list(d.title_include_keywords),
    title_exclude_keywords: list(d.title_exclude_keywords),
    company_filter: list(d.company_filter), company_exclude: list(d.company_exclude),
    exclude_active_companies: !!d.exclude_active_companies,
    auto_scoring_depth: d.auto_scoring_depth, selected_resume_ids: d.selected_resume_ids,
    run_interval_minutes: clamp(d.run_interval_minutes, 'run_interval_minutes') ?? 0,
    category: d.category.trim() || null, priority: clamp(d.priority, 'priority'),
  }
  // Only keyword searches hold lists; the backend refuses them anywhere else.
  if (d.search_mode === 'keyword') {
    const list = termList(d)
    p.search_terms = list
    p.search_term = (list ? (list.find((t) => t.enabled) || list[0]) : d.terms[0])?.term || null
    p.job_types = d.types_listed || d.job_types.length > 1 ? d.job_types : null
    p.job_type = d.job_types[0]
    p.group_budget = clamp(d.group_budget, 'group_budget')
  }
  // location and country are keyword- and Apify-search fields only — sending them
  // for levels_fyi / jobright / freehire / extension searches means nothing.
  if (d.search_mode === 'keyword' || d.search_mode === 'apify') {
    p.location = d.location || ''
    p.country = d.country || DEFAULT_COUNTRY
  }
  // Creative boards and Eluta take a city name; Himalayas and Behance read Country.
  if (d.search_mode === 'creative' || d.search_mode === 'himalayas' || d.search_mode === 'eluta') {
    p.location = d.location || ''
    p.country = d.country || DEFAULT_COUNTRY
  }
  if (d.search_mode === 'usajobs') { p.location = d.location || ''; p.source_options = usajobsPayload(d.source_options) }
  return p
}

// The country list belongs to the jobspy library, so the backend serves it and
// this screen keeps no copy. It never changes while the page is open — one fetch
// per page load, shared by the new-search form and every edit form.
let countryCache = null

function useCountries() {
  const [list, setList] = useState(countryCache || [])
  useEffect(() => {
    if (countryCache) return
    api.get('/searches/countries')
      .then(({ data }) => { countryCache = (data || []).map((c) => [c.value, c.label]); setList(countryCache) })
      .catch(() => { /* silent — the Select shows its placeholder and the stored value stays untouched */ })
  }, [])
  return list
}

// What a run with these settings would ask, and what its boards cannot do: the backend counts,
// so that the editor and the run never disagree. Kept per combination for the life of the page.
const planCache = new Map()

function useQueryPlan(on, terms, types, sources) {
  const key = `${terms}|${types.join(',')}|${sources.join(',')}`
  const [, redraw] = useState(0)
  const last = useRef(null)
  const failed = useRef(null)
  useEffect(() => {
    if (!on || planCache.has(key)) return undefined
    let live = true
    const h = setTimeout(() => {
      api.get('/searches/query-plan', { params: { terms, job_types: types.join(','), sources: sources.join(',') } })
        .then(({ data }) => { if (Array.isArray(data?.notes)) planCache.set(key, data); if (live) redraw((n) => n + 1) })
        .catch(() => { failed.current = key; if (live) redraw((n) => n + 1) })      // the count is a hint: saving does not need it
    }, 200)
    return () => { live = false; clearTimeout(h) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [on, key])
  if (planCache.has(key)) last.current = planCache.get(key)
  // The last answer keeps its place until the next one is here, but its numbers are not those of
  // the terms on screen: `current` says whether they are.
  return on && last.current ? { ...last.current, current: planCache.has(key), failed: failed.current === key } : null
}

const count = (n, noun) => `${n} ${noun}${n === 1 ? '' : 's'}`

// ── small pieces ─────────────────────────────────────────────────────────────
function Cell({ label, value, onChange, mono, placeholder, span, sub, disabled, options, type, min, max, maxLength }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 4, gridColumn: span ? `span ${span}` : undefined, minWidth: 0 }}>
      <Label>{label}</Label>
      {options
        ? <Select value={value} options={options} onPick={onChange} disabled={disabled} mono={mono}
            ariaLabel={label} style={{ flex: '0 0 auto', width: '100%' }} />
        : <Input type={type || 'text'} value={value} disabled={disabled} placeholder={placeholder} min={min} max={max}
            maxLength={maxLength} mono={mono} ariaLabel={label} onChange={onChange} />}
      {sub && <Helper size="xs" style={{ textWrap: 'pretty' }}>{sub}</Helper>}
    </div>
  )
}
const Chip = ({ on, label, badge, onClick }) => (
  <Pill size="sm" on={on} onClick={onClick}>
    <span>{on ? '✓' : '○'}</span>{label}
    {badge && <Tag tone="warn">{badge}</Tag>}
  </Pill>
)
// The two call sites live inside the edit form, whose own wrapper already calls
// stopPropagation on the clickable card behind it, so the cells need none.
const DepthPills = ({ value, onPick }) => (
  <Segmented size="sm" ariaLabel="Auto-scoring depth" value={value} onChange={onPick}
    options={DEPTHS.map((d) => ({ value: d.id, label: d.label, hint: d.hint, dots: d.dots }))}
    style={{ height: 31 }} />
)

// ── the shared config form (new + edit) ──────────────────────────────────────
function ConfigForm({ d, set, resumes, personaPopulated }) {
  const m = d.search_mode
  const ext = isExt(m)
  const countries = useCountries()
  const apifyBoards = useApifyBoards()
  const picks = selectedNames(resumes, d.selected_resume_ids)
  // The board list can land after the user picks the Apify mode: a board-less Apify draft gets the default then.
  // Keyed on the list only, so a board the user unticks later stays unticked.
  useEffect(() => {
    if (m === 'apify' && apifyBoards.length && !d.sources.length) set({ sources: [apifyBoards[0].value] })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [apifyBoards])
  const toggleSrc = (id) => set({ sources: d.sources.includes(id) ? d.sources.filter((x) => x !== id) : [...d.sources, id] })
  const note = noteFor(m)
  const nTerms = d.terms.filter((t) => t.enabled).length
  const nBoards = d.sources.filter((x) => x !== 'direct').length
  const plan = useQueryPlan(m === 'keyword', Math.max(1, nTerms), d.job_types, d.sources)
  const hadLimit = useRef(false)      // stays shown while it is being cleared
  if (d.group_budget !== '') hadLimit.current = true
  const [keepOne, setKeepOne] = useState(false)
  const toggleType = (t) => {
    const next = JOB_TYPES.map(([k]) => k).filter((k) => (k === t ? !d.job_types.includes(k) : d.job_types.includes(k)))
    setKeepOne(!next.length)
    if (next.length) set({ job_types: next })
  }
  const excluded = d.title_exclude_keywords.split(',').map((x) => x.trim().toLowerCase())
  const juniorWords = ['intern', 'junior', 'associate'].filter((w) => !excluded.includes(w))

  const fields = []
  fields.push(<Cell key="name" label="Name" value={d.name} onChange={(v) => set({ name: v })} placeholder="e.g. TPM roles — Tier 1" />)
  if (ext) {
    fields.push(<Cell key="mode" label="Mode" span={2} disabled
      value={m === 'extension' ? 'Extension (manual Save-to-Feed)' : 'LinkedIn Extension (passive capture)'} onChange={() => {}} />)
  } else {
    fields.push(<Cell key="mode" label="Mode" span={m === 'keyword' ? 2 : undefined} value={m} options={MODE_OPTIONS} onChange={(v) => {
      const patch = { search_mode: v }
      // The other modes take one term: carry it over, both ways.
      if (m === 'keyword' && v !== 'keyword') patch.search_term = (d.terms.find((t) => t.enabled) || d.terms[0])?.term || d.term_text.trim()
      if (v === 'keyword' && !d.terms.length && d.search_term.trim()) patch.terms = [{ term: d.search_term.trim(), enabled: true }]
      patch.sources = v === 'apify' ? apifyBoards.slice(0, 1).map((b) => b.value) : defaultSources(v)
      set(patch)
    }} />)
  }
  if (m === 'keyword') {
    fields.push(
      <TermsEditor key="terms" d={d} set={set} />,
      <Cell key="loc" label="Location" value={d.location} onChange={(v) => set({ location: v })} placeholder="e.g. Toronto"
        sub="A city or a region. Country adds the country. For remote work set Remote and leave this empty." />,
      <Cell key="ctry" label="Country" value={d.country} options={countries} onChange={(v) => set({ country: v })}
        sub="The only country source. Every board receives it." />,
      <Cell key="rem" label="Remote" value={d.is_remote} options={[['', 'Any'], ['true', 'Remote only'], ['false', 'On-site only']]} onChange={(v) => set({ is_remote: v })}
        sub="Indeed, Glassdoor and Google apply it. LinkedIn ignores it without login, so LinkedIn rows can be on-site." />,
      <Cell key="ho" label="Hours old · 0–720" mono type="number" min={BOUNDS.hours_old[0]} max={BOUNDS.hours_old[1]} value={d.hours_old} onChange={(v) => set({ hours_old: v })} />,
      <Cell key="rw" label="Results per term · 1–500" mono type="number" min={BOUNDS.results_wanted[0]} max={BOUNDS.results_wanted[1]} value={d.results_wanted} onChange={(v) => set({ results_wanted: v })}
        sub="Asked from each board" />,
    )
    // A limit that is set binds whatever the search asks, so it is never hidden.
    if (nTerms > 1 || d.job_types.length > 1 || hadLimit.current) {
      const unset = !plan?.current ? '' : plan.queries > 1 ? `${plan.new_jobs_limit}` : 'no limit'
      fields.push(<Cell key="gb" label="New jobs per run · 1–5000" mono type="number" min={BOUNDS.group_budget[0]} max={BOUNDS.group_budget[1]} value={d.group_budget} onChange={(v) => set({ group_budget: v })}
        placeholder={unset} sub={`The most this search may add. The rest wait for the next run.${unset && ` Empty = ${unset}.`}`} />)
    }
  } else if (m === 'levels_fyi') {
    fields.push(
      <Cell key="mp" label="Max pages · 1–50" mono type="number" min={BOUNDS.max_pages[0]} max={BOUNDS.max_pages[1]} value={d.max_pages} onChange={(v) => set({ max_pages: v })} />,
      <Cell key="url" label="Levels.fyi URL · filters applied" mono span={3} value={d.direct_url} onChange={(v) => set({ direct_url: v })}
        placeholder="https://www.levels.fyi/jobs/location/united-states?jobFamilySlugs=software-engineer" />,
    )
  } else if (m === 'jobright') {
    fields.push(
      <Cell key="term" label="Search term · optional" value={d.search_term} onChange={(v) => set({ search_term: v })} placeholder="Leave empty for AI recommendations" />,
      <Cell key="rw" label="Results wanted · 20–500" mono type="number" min={BOUNDS.results_wanted_jobright[0]} max={BOUNDS.results_wanted_jobright[1]} value={d.results_wanted} onChange={(v) => set({ results_wanted: v })} />,
      <Cell key="ms" label="Min score · 0–100" mono type="number" min={BOUNDS.min_fit_score[0]} max={BOUNDS.min_fit_score[1]} value={d.min_fit_score} onChange={(v) => set({ min_fit_score: v })} placeholder="0 = no filter" />,
    )
  } else if (m === 'freehire') {
    fields.push(
      <Cell key="term" label="Search term · required without a URL" mono value={d.search_term} onChange={(v) => set({ search_term: v })} placeholder="e.g. golang backend"
        sub="Added to the URL filters. Must appear in the posting text." />,
      <Cell key="url" label="freehire.me URL · required without a term" mono span={2} value={d.direct_url} onChange={(v) => set({ direct_url: v })}
        placeholder="https://freehire.me/?role=backend&seniority=senior&countries=us"
        sub="Role, seniority, countries and posting age are taken from the URL as is" />,
      <Cell key="rw" label="Results wanted · 1–500" mono type="number" min={BOUNDS.results_wanted[0]} max={BOUNDS.results_wanted[1]} value={d.results_wanted} onChange={(v) => set({ results_wanted: v })} />,
    )
  } else if (m === 'apify') {
    fields.push(
      <Cell key="term" label="Search term · required" mono value={d.search_term} onChange={(v) => set({ search_term: v })} placeholder="e.g. technical program manager" />,
      <Cell key="loc" label="Location" value={d.location} onChange={(v) => set({ location: v })} placeholder="e.g. Austin"
        sub="A city or a region. Empty = the whole country." />,
      <Cell key="ctry" label="Country" value={d.country} options={countries} onChange={(v) => set({ country: v })} />,
      <Cell key="rem" label="Remote" value={d.is_remote} options={[['', 'Any'], ['true', 'Remote only']]} onChange={(v) => set({ is_remote: v })}
        sub="LinkedIn ignores it without login. On LinkedIn, Remote only drops the postings that say hybrid or on-site." />,
      <Cell key="ho" label="Hours old · 0–720" mono type="number" min={BOUNDS.hours_old[0]} max={BOUNDS.hours_old[1]} value={d.hours_old} onChange={(v) => set({ hours_old: v })}
        sub="Rounded up to the steps of each board (see Boards)" />,
      <Cell key="rw" label="Results wanted · 1–200 per board" mono type="number" min={BOUNDS.results_wanted_apify[0]} max={BOUNDS.results_wanted_apify[1]} value={d.results_wanted} onChange={(v) => set({ results_wanted: v })} />,
    )
  } else if (m === 'caribbeanjobs') {
    fields.push(
      <Cell key="term" label="Search term · required without a URL" mono value={d.search_term} onChange={(v) => set({ search_term: v })} placeholder="e.g. software engineer, developer"
        sub="Comma-separated alternatives are searched separately and merged. The board ANDs bare words, so keep each term short." />,
      <Cell key="url" label="caribbeanjobs.com URL · required without a term" mono span={2} value={d.direct_url} onChange={(v) => set({ direct_url: v })}
        placeholder="https://www.caribbeanjobs.com/ShowResults.aspx?Keywords=engineer&Location=123"
        sub="Keywords, Location, Category and job type are taken from the URL as is" />,
      <Cell key="rw" label="Results wanted · 1–500" mono type="number" min={BOUNDS.results_wanted[0]} max={BOUNDS.results_wanted[1]} value={d.results_wanted} onChange={(v) => set({ results_wanted: v })} />,
    )
  } else if (m === 'creative') {
    fields.push(
      <Cell key="term" label="Search term · required" mono value={d.search_term} onChange={(v) => set({ search_term: v })} placeholder="e.g. illustrator" />,
      <Cell key="loc" label="Location" value={d.location} onChange={(v) => set({ location: v })} placeholder="e.g. Vancouver"
        sub="One city name. Behance ignores it." />,
      <Cell key="ctry" label="Country" value={d.country} options={countries} onChange={(v) => set({ country: v })}
        sub="Behance on Remote searches: jobs open to this country, worldwide jobs included." />,
      <Cell key="rem" label="Remote" value={d.is_remote} options={[['', 'Any'], ['true', 'Remote only']]} onChange={(v) => set({ is_remote: v })} />,
      <Cell key="ho" label="Hours old · 0–720" mono type="number" min={BOUNDS.hours_old[0]} max={BOUNDS.hours_old[1]} value={d.hours_old} onChange={(v) => set({ hours_old: v })}
        sub="0 = no age limit. Behance freelance briefs carry no date." />,
      <Cell key="rw" label="Results wanted · 1–500 per board" mono type="number" min={BOUNDS.results_wanted[0]} max={BOUNDS.results_wanted[1]} value={d.results_wanted} onChange={(v) => set({ results_wanted: v })} />,
    )
  } else if (m === 'himalayas') {
    fields.push(
      <Cell key="term" label="Search term · required" mono value={d.search_term} onChange={(v) => set({ search_term: v })} placeholder="e.g. designer" />,
      <Cell key="ctry" label="Country" value={d.country} options={countries} onChange={(v) => set({ country: v })}
        sub="Jobs open to this country, worldwide jobs included." />,
      <Cell key="ho" label="Hours old · 0–720" mono type="number" min={BOUNDS.hours_old[0]} max={BOUNDS.hours_old[1]} value={d.hours_old} onChange={(v) => set({ hours_old: v })} sub="0 = no age limit" />,
      <Cell key="rw" label="Results wanted · 1–500" mono type="number" min={BOUNDS.results_wanted[0]} max={BOUNDS.results_wanted[1]} value={d.results_wanted} onChange={(v) => set({ results_wanted: v })} />,
    )
  } else if (m === 'eluta') {
    fields.push(
      <Cell key="term" label="Search term · required" mono value={d.search_term} onChange={(v) => set({ search_term: v })} placeholder="e.g. designer" />,
      <Cell key="loc" label="Location" value={d.location} onChange={(v) => set({ location: v })} placeholder="e.g. Vancouver"
        sub="A city, 50 km around it. Empty = all of Canada." />,
      <Cell key="ho" label="Hours old · 0–720" mono type="number" min={BOUNDS.hours_old[0]} max={BOUNDS.hours_old[1]} value={d.hours_old} onChange={(v) => set({ hours_old: v })} sub="0 = no age limit" />,
    )
  } else if (m === 'remote_rocketship') {
    fields.push(
      <Cell key="url" label="Remote Rocketship link · required" mono span={3} value={d.direct_url} onChange={(v) => set({ direct_url: v })}
        placeholder="https://www.remoterocketship.com/remote-jobs/?jobTitle=..." sub="The link of the results page, with the filters set on Remote Rocketship" />,
      <Cell key="ho" label="Hours old · 0–720" mono type="number" min={BOUNDS.hours_old[0]} max={BOUNDS.hours_old[1]} value={d.hours_old} onChange={(v) => set({ hours_old: v })} sub="The site has no date filter; 0 = no age limit" />,
      <Cell key="rw" label="Results wanted · 1–500" mono type="number" min={BOUNDS.results_wanted[0]} max={BOUNDS.results_wanted[1]} value={d.results_wanted} onChange={(v) => set({ results_wanted: v })}
        sub="20 results a page" />,
    )
  } else if (m === 'hiring_cafe') {
    fields.push(
      <Cell key="url" label="hiring.cafe link · required" mono span={3} value={d.direct_url} onChange={(v) => set({ direct_url: v })}
        placeholder="https://hiring.cafe/?searchState=..." sub="The link of the results page, with the filters set on hiring.cafe" />,
      <Cell key="ho" label="Hours old · 0–720" mono type="number" min={BOUNDS.hours_old[0]} max={BOUNDS.hours_old[1]} value={d.hours_old} onChange={(v) => set({ hours_old: v })} sub="0 = no age limit" />,
      <Cell key="rw" label="Results wanted · 1–500" mono type="number" min={BOUNDS.results_wanted[0]} max={BOUNDS.results_wanted[1]} value={d.results_wanted} onChange={(v) => set({ results_wanted: v })}
        sub="40 results a page" />,
    )
  } else if (m === 'usajobs') {
    fields.push(...usajobsCells({ d, set, Cell, resultsWanted:
      <Cell key="rw" label="Results wanted · 1–500" mono type="number" min={BOUNDS.results_wanted[0]} max={BOUNDS.results_wanted[1]} value={d.results_wanted} onChange={(v) => set({ results_wanted: v })} /> }))
  } else if (m === 'trulyremote') {
    // The whole board is read on every run; this caps the new jobs whose pages one run opens.
    fields.push(
      <Cell key="rw" label="New jobs per run · 1–500" mono type="number" min={BOUNDS.results_wanted[0]} max={BOUNDS.results_wanted[1]} value={d.results_wanted} onChange={(v) => set({ results_wanted: v })}
        sub="The whole board is read; this caps how many new jobs’ pages one run opens" />,
    )
  }

  return (
    <>
      <div style={{ display: 'grid', gridTemplateColumns: '1.2fr 1fr 1fr', gap: 10 }}>{fields}</div>

      {note && (
        <div className={note[1]} style={{ padding: '9px 12px', borderRadius: 'var(--radius-cell)', fontSize: 11.5, lineHeight: '17px', textWrap: 'pretty' }}>{note[0]}</div>
      )}
      {/* Visible text, like the keyword boards' blocked note: the site's block and its terms. */}
      {(MODE_BLOCKS[m] || MODE_TERMS[m]) && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
          {MODE_BLOCKS[m] && <Helper>{BLOCKED_BADGE}: {MODE_BLOCKS[m]}</Helper>}
          {MODE_TERMS[m] && <Helper style={{ color: 'var(--warn)' }}>{MODE_TERMS[m]}</Helper>}
        </div>
      )}

      {m === 'keyword' && (
        <div role="group" aria-label="Job types" style={{ display: 'flex', alignItems: 'center', gap: 7, flexWrap: 'wrap' }}>
          <Label style={{ marginRight: 3 }}>Job types</Label>
          {JOB_TYPES.map(([id, label]) => <Chip key={id} on={d.job_types.includes(id)} label={label} onClick={() => toggleType(id)} />)}
          <span role="status">{keepOne && <Helper>Keep at least one job type on.</Helper>}</span>
          {d.job_types.includes('contract') && <Helper style={{ flexBasis: '100%' }}>A Contract filter does not say whether a job is W-2, how many hours it is or what benefits it has. Check the posting.</Helper>}
        </div>
      )}
      {m === 'keyword' && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 7, flexWrap: 'wrap' }}>
          <Label style={{ marginRight: 3 }}>Sources</Label>
          {SOURCES.map(([id, label]) => <Chip key={id} on={d.sources.includes(id)} label={label} badge={SOURCE_BLOCKS[id] && BLOCKED_BADGE} onClick={() => toggleSrc(id)} />)}
          {/* Visible text, not a hover title, so keyboard and screen-reader users get the reason too. */}
          <Helper style={{ flexBasis: '100%' }}>{BLOCKED_BADGE}: {Object.values(SOURCE_BLOCKS).join(' ')}</Helper>
        </div>
      )}
      {plan && nBoards > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
          <span style={{ fontSize: 12, lineHeight: '18px', color: 'var(--text-2)' }}>
            {count(Math.max(1, nTerms), 'term')}{d.job_types.length > 1 && `, ${d.job_types.length} job types`} on {count(nBoards, 'board')}:{' '}
            {plan.current
              ? <><b>{count(plan.requests, 'request')} a run</b>{d.results_wanted > 0 && `, up to ${(plan.requests * Math.min(500, d.results_wanted)).toLocaleString('en-US')} results before repeats are removed`}.</>
              : plan.failed ? 'the requests could not be counted.' : 'counting the requests…'}
          </span>
          <QueryNotes notes={plan.notes} />
        </div>
      )}
      {m === 'apify' && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 7, flexWrap: 'wrap' }}>
          <Label style={{ marginRight: 3 }}>Boards</Label>
          {apifyBoards.map((b) => <Chip key={b.value} on={d.sources.includes(b.value)} label={b.label} onClick={() => toggleSrc(b.value)} />)}
          <Helper>Each board is a separate Apify run</Helper>
          {apifyBoards.filter((b) => d.sources.includes(b.value)).map((b) => <Helper key={b.value} size="xs" style={{ flexBasis: '100%' }}>{b.label}: {b.hint}</Helper>)}
        </div>
      )}
      {m === 'creative' && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 7, flexWrap: 'wrap' }}>
          <Label style={{ marginRight: 3 }}>Boards</Label>
          {CREATIVE_BOARDS.map(([id, label]) => <Chip key={id} on={d.sources.includes(id)} label={label} onClick={() => toggleSrc(id)} />)}
          <Helper>Free; Apify has paid Behance and Hollylist boards as a fallback</Helper>
        </div>
      )}
      {m === 'usajobs' && <UsajobsChoices d={d} set={set} />}
      {m === 'linkedin_personal' && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 7, flexWrap: 'wrap' }}>
          <Label style={{ marginRight: 3 }}>Collections</Label>
          {COLLECTIONS.map(([id, label]) => <Chip key={id} on={d.sources.includes(id)} label={label} onClick={() => toggleSrc(id)} />)}
          <Helper>Credentials are in Settings › Accounts</Helper>
        </div>
      )}

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
        <Cell label="Title include · comma-separated" mono value={d.title_include_keywords} onChange={(v) => set({ title_include_keywords: v })} placeholder="e.g. backend, platform" />
        <Cell label="Title exclude" mono value={d.title_exclude_keywords} onChange={(v) => set({ title_exclude_keywords: v })} placeholder="e.g. manager, sales"
          sub={juniorWords.length > 0 && <Link onClick={() => set({ title_exclude_keywords: [d.title_exclude_keywords.trim().replace(/,$/, ''), ...juniorWords].filter(Boolean).join(', ') })}>Also exclude {juniorWords.join(', ')}</Link>} />
        <Cell label="Company include · exact" value={d.company_filter} onChange={(v) => set({ company_filter: v })} placeholder="Any" />
        <Cell label="Company exclude · exact" value={d.company_exclude} onChange={(v) => set({ company_exclude: v })} placeholder="e.g. Walmart, CommScope" />
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '1.2fr 1fr 1fr', gap: 10 }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
          <Label>Auto-scoring</Label>
          <DepthPills value={d.auto_scoring_depth} onPick={(v) => set({ auto_scoring_depth: v })} />
          <Helper size="xs">How deeply new results are scored as they arrive</Helper>
        </div>
        {!ext ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <Label>Run interval · min</Label>
            <Input type="number" min={BOUNDS.run_interval_minutes[0]} max={BOUNDS.run_interval_minutes[1]} mono
              value={d.run_interval_minutes} onChange={(v) => set({ run_interval_minutes: v })}
              ariaLabel="Run interval in minutes" style={{ width: 110 }} />
            <Helper size="xs">0 follows the global schedule from Settings</Helper>
          </div>
        ) : <div />}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
          <Label>Import rules</Label>
          <div style={{ display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 6, minHeight: 31 }}>
            <Check checked={d.exclude_active_companies} label="Skip my active companies"
              title="Leaves out jobs from companies you scrape (active in Companies, aliases included): their own careers page already brings those in"
              onChange={(v) => set({ exclude_active_companies: v })} />
            {m === 'jobright' && <Check checked={d.require_salary} label="Require salary" title="Drop results without a listed salary"
              onChange={(v) => set({ require_salary: v })} />}
          </div>
        </div>
        {(resumes.length > 0 || personaPopulated) && (
          <div role="group" aria-label="Score new jobs against" style={{ gridColumn: '1 / -1', display: 'flex', flexDirection: 'column', gap: 5 }}>
            <Label>Score new jobs against</Label>
            <ResumeChips resumes={resumes} personaPopulated={personaPopulated} selected={d.selected_resume_ids}
              toggle={(id) => set({ selected_resume_ids: toggled(d.selected_resume_ids, id) })} />
            <Helper size="xs">{picks.length ? `Jobs of this search are scored against ${picks.join(', ')}.` : 'Nothing selected, so new jobs use your default résumé from Settings.'} A company with résumés of its own keeps those.</Helper>
          </div>
        )}
        <Cell label="Category" value={d.category} maxLength={60} onChange={(v) => set({ category: v })} placeholder="e.g. Contract work"
          sub="Searches with the same category are listed together" />
        <Cell label="Order · 0–999" mono type="number" min={BOUNDS.priority[0]} max={BOUNDS.priority[1]} value={d.priority} onChange={(v) => set({ priority: v })}
          sub="Lower numbers are listed and run first. Empty = last" />
      </div>
    </>
  )
}

// ── main screen ──────────────────────────────────────────────────────────────
export default function Searches() {
  const navigate = useNavigate()
  const apifyBoards = useApifyBoards()
  const [searches, setSearches] = useState([])
  const [resumes, setResumes] = useState([])
  const [personaPopulated, setPersonaPopulated] = useState(false)
  const [downMap, setDownMap] = useState({})
  const [running, setRunning] = useState({})
  const [editing, setEditing] = useState(null)
  const [menuFor, setMenuFor] = useState(null)
  const [draft, setDraft] = useState(null)
  const [newOpen, setNewOpen] = useState(false)
  const [newDraft, setNewDraft] = useState(NEW_DRAFT)
  const [nextRun, setNextRun] = useState(null)
  const [test, setTest] = useState(null)       // {name, data} | {name, error}
  const [testingId, setTestingId] = useState(null)
  const [confirm, setConfirm] = useState(null)   // the shared destructive-confirm dialog
  const [busy, setBusy] = useState(null)      // 'new' | search id while a POST/PATCH is in flight
  const [testTab, setTestTab] = useState('all')
  const [reload, setReload] = useState(0)   // "Try again" re-arms the settle below
  const [loadErr, setLoadErr] = useState(null)
  const [stopping, setStopping] = useState({})   // searches whose run was asked to stop
  const [live, setLive] = useState('')           // read out by screen readers when a run ends
  const [examples, setExamples] = useState(false)   // the examples menu of the New form
  const [picked, setPicked] = useState(null)     // null, or the Set of ids ticked for pause / resume
  const [notChanged, setNotChanged] = useState({})   // id -> why the last pause / resume skipped it
  const { toasts, push: pushToast, dismiss: dismissToast } = useToasts()
  const mounted = useRef(true)
  useEffect(() => () => { mounted.current = false }, [])
  // For the résumé picker of the editor. Without an answer the row is simply not offered.
  useEffect(() => {
    api.get('/resumes', { params: { is_base: true } }).then(({ data }) => setResumes(Array.isArray(data) ? data : [])).catch(() => { /* silent */ })
    api.get('/persona').then(({ data }) => setPersonaPopulated(Object.keys(data?.resume_content || {}).length > 0)).catch(() => { /* silent */ })
  }, [])

  const load = useCallback(async () => {
    try {
      const { data } = await api.get('/searches')
      setSearches(data); setLoadErr(null)
      return data
    } catch (e) {
      console.error(e); setLoadErr(errText(e, 'Could not load your searches'))
      pushToast({ kind: 'error', msg: errText(e, 'Could not load your searches') })
      return null
    }
  }, [pushToast])
  // Health + the schedule are re-read after every mutation and whenever a run
  // finishes, not only on mount; failures stay silent and keep the last value.
  const loadAux = useCallback(() => Promise.all([
    api.get('/health/entities').then(({ data }) => { const m = {}; (data.searches || []).forEach((s) => { m[s.id] = s.reason }); setDownMap(m) }).catch(() => { /* silent — a failure leaves the last verdict in place */ }),
    api.get('/scheduler/jobs').then(({ data }) => {
      const j = (data || []).find((x) => x.id === 'scrape_all')
      if (j?.next_run) setNextRun(j.next_run)
    }).catch(() => { /* silent — the “next run” hint keeps its last value */ }),
  ]), [])
  // Cards, health verdicts, next-sweep time and the running set settle together —
  // otherwise cards render before verdicts, growing amber edges a beat later.
  const { ready } = useSettled([
    () => load(),
    () => loadAux(),
    () => api.get('/monitor/active').then(({ data }) => { const m = {}; (data || []).filter(isSearchRun).forEach((r) => { if (r.scope_key) m[r.scope_key] = r.waiting ? 'waiting' : true }); setRunning(m) }).catch(() => { /* silent: poller — the interval below retries */ }),
  ], reload)

  // Runs that ended since the last look: re-read the cards, then say how each one went.
  const finished = useCallback(async (ids) => {
    loadAux()
    const rows = await load()
    const said = ids.map((id) => {
      const row = (rows || []).find((s) => s.id === id)
      if (!row) return null
      if (stoppingRef.current[id]) {
        const kept = row.search_mode === 'keyword' ? 'Jobs it had already fetched are kept'
          : isPaid(row) ? 'Nothing from this run was saved; the results Apify has already billed are lost' : 'Nothing from this run was saved'
        pushToast({ kind: 'success', msg: `“${row.name}” stopped. ${kept}` })
        return null
      }
      return row.last_error ? `“${row.name}” finished with a problem: ${row.last_error}` : `“${row.name}” finished: ${row.last_new_jobs ?? 0} new jobs.`
    }).filter(Boolean)
    setStopping((m) => Object.fromEntries(Object.entries(m).filter(([id]) => !ids.includes(id))))
    if (said.length) setLive(said.join(' '))
  }, [load, loadAux, pushToast])

  // One interval for the life of the screen — state and callbacks are read via
  // refs so a fresh `running`/`load` value each tick doesn't tear it down.
  const runningRef = useRef(running)
  const stoppingRef = useRef(stopping)
  const cbRef = useRef({ finished })
  useEffect(() => { runningRef.current = running }, [running])
  useEffect(() => { stoppingRef.current = stopping }, [stopping])
  useEffect(() => { cbRef.current = { finished } }, [finished])
  useEffect(() => {
    const h = setInterval(async () => {
      if (!Object.keys(runningRef.current).length) return
      try {
        const { data } = await api.get('/monitor/active')
        if (!mounted.current) return
        const m = {}; (data || []).filter(isSearchRun).forEach((r) => { if (r.scope_key) m[r.scope_key] = r.waiting ? 'waiting' : true })
        const gone = Object.keys(runningRef.current).filter((k) => !m[k])
        if (gone.length) cbRef.current.finished(gone)
        setRunning((prev) => {
          const pk = Object.keys(prev)
          // keep the same object when nothing changed - otherwise every tick
          // re-rendered the whole list for nothing
          return (pk.length === Object.keys(m).length && pk.every((k) => m[k] === prev[k])) ? prev : m
        })
      } catch { /* retry */ }
    }, 3000)
    return () => clearInterval(h)
  }, [])

  // Relative times ("last run 3d ago", the countdown) are computed at render, so
  // without this tick they'd freeze until some other state changed.
  const [tick, setTick] = useState(0)
  useEffect(() => {
    const h = setInterval(() => setTick((t) => t + 1), 60000)
    return () => clearInterval(h)
  }, [])

  useEffect(() => {
    const onDoc = () => setMenuFor(null)
    // Test modal is the top layer — Escape closes it alone; otherwise Escape closes
    // whichever editor is open, resetting the New-search draft like Cancel does.
    const onKey = (e) => {
      if (e.key !== 'Escape' || confirm) return     // the confirm dialog closes itself
      setMenuFor(null)
      if (test) { setTest(null); writeTestRec(null); return }   // dismissed on purpose — don't restore it on the next load
      if (editing) setEditing(null)
      if (newOpen) { setNewOpen(false); setNewDraft(NEW_DRAFT) }
      if (!editing && !newOpen) setPicked(null)
    }
    document.addEventListener('click', onDoc); document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('click', onDoc); document.removeEventListener('keydown', onKey) }
  }, [test, editing, newOpen, confirm])

  const nActive = searches.filter((s) => s.active).length
  // A hard-failed source is the most specific verdict, so it outranks the generic
  // ones below — otherwise "9 seen, +0 new" reads like a quiet day.
  const sourceWarnOf = (s) => {
    const errs = s.last_source_errors || []
    if (!errs.length) return null
    // A board still waiting after an earlier refusal was not asked at all; the card says until when.
    const text = errs.map((e) => (notAsked(e.error)
      ? `${e.label || e.source} was not asked, it refused an earlier request` : `${e.label || e.source} failed (${e.error})`)).join(' · ')
    const t = isGroup(s) && (s.last_query_breakdown || {}).totals
    return t ? `Last run: ${text} · ${t.fetched} fetched, ${t.new} new from the rest` : `${text} on the last run`
  }
  // a failed source wins; then an error; then health's 3-run verdict; then a
  // single clean-but-empty run
  const warnTextOf = (s) => sourceWarnOf(s) || s.last_error || downMap[s.id]
    || (s.last_run_warning ? 'Last run finished cleanly but returned no jobs' : null)
  // A paused search or an acknowledged warning is muted on the card ("paused"),
  // not driving the ▲/amber/header/rail — the backend re-raises it once a newer run fails.
  const warnMuted = (s) => !s.active || !!s.warning_acknowledged
  const warnOf = (s) => { const t = warnTextOf(s); return t && !warnMuted(s) ? t : null }
  const mutedWarnOf = (s) => {
    const t = warnTextOf(s)
    if (!t || !warnMuted(s)) return null
    return `${t} · ${s.active ? `acknowledged ${ago(s.warning_acknowledged_at)}` : 'paused'}`
  }
  // Header count uses health's verdict alone — same source as the rail's “N need
  // attention”; the row ▲ and drawer banner keep the broader warnOf() predicate.
  const nWarn = searches.filter((s) => s.active && downMap[s.id]).length
  // Warm start: counts and next-sweep time match the pre-refresh frame (the
  // countdown recomputes from the cached timestamp), then reconcile on settle.
  // `!loadErr`: a settled-but-failed load carries zeroes, and neither the cache
  // nor the subtitle may claim them (R4-T2A-08 / R4-T2B-03).
  const { warm: sub, style: subStyle } = useWarm('searches', ready
    ? { n: searches.length, active: nActive, warn: nWarn, next: nextRun }
    : null, ready, !loadErr)
  const countLine = useMemo(() => {
    if (!sub) return loadErr ? DASH : NBSP
    const nxt = until(sub.next)
    return [
      `${sub.n} config${sub.n === 1 ? '' : 's'}`,
      `${sub.active} active`,
      ...(sub.warn ? [`${sub.warn} need attention`] : []),
      ...(nxt ? [nxt === 'due now' ? 'next scheduled run due now' : `next scheduled run in ${nxt}`] : []),
    ].join(' · ')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sub && sub.n, sub && sub.active, sub && sub.warn, sub && sub.next, tick, loadErr])

  const openEdit = (s) => { setMenuFor(null); if (editing === s.id) { setEditing(null); return } setEditing(s.id); setDraft(draftOf(s)) }
  const fail = (e, fallback) => { console.error(e); pushToast({ kind: 'error', msg: errText(e, fallback) }) }
  // The shell re-reads its rail badges on this event — every mutation that
  // changes how many searches exist fires it.
  const bumpCounts = () => window.dispatchEvent(new CustomEvent('jn:counts-changed'))
  // The backend starts a new (or newly switched) Apify search paused, since every run bills
  // the Apify account; say so, or the card's "Paused" would look like a glitch.
  const notePaused = (row, verb) => {
    if (row?.search_mode !== 'apify' && !needsKey(row?.search_mode) && row?.active === false) pushToast({ kind: 'success', msg: `“${row.name}” ${verb} paused. Press Paused on its card to start it` })
    if (row?.search_mode === 'apify' && row.active === false) pushToast({ kind: 'success', msg: `“${row.name}” ${verb} paused. Apify bills every run, so resume it once the boards and Results wanted look right` })
    else if (needsKey(row?.search_mode) && row.active === false) pushToast({ kind: 'success', msg: `“${row.name}” ${verb} paused. Save your key in Settings, run a Test, then resume it` })
  }
  const save = async (s) => {
    if (busy) return
    const { d: ready, error } = settleDraft(draft)
    if (error) { setDraft(ready); pushToast({ kind: 'error', msg: `Not saved. ${error}` }); return }
    setBusy(s.id)
    try {
      const { data } = await api.patch(`/searches/${s.id}`, toPayload(ready)); setEditing(null); load(); loadAux()
      if (s.search_mode !== data?.search_mode && data?.active === false && s.active) { bumpCounts(); notePaused(data, 'is') }
    } catch (e) { fail(e, 'Could not save this search') }
    finally { if (mounted.current) setBusy(null) }
  }
  // An example fills the form and nothing else. Terms the user typed stay; those of another
  // example are replaced. The name follows it until the user types one.
  const fromExample = (d) => d.example && d.search_mode === 'keyword'
  const applyExample = (x) => {
    setExamples(false)
    setNewDraft((d) => {
      const before = EXAMPLES.find((y) => y.key === d.example)
      const typed = d.terms.filter((t) => !before?.terms.includes(t.term))
      const r = addTyped(typed, formatTerms(x.terms))
      return { ...d, example: x.key, terms: r.terms, job_types: x.job_types,
        name: !d.name.trim() || d.name === before?.label ? x.label : d.name,
        term_note: { text: `Filled in the example “${x.label}”. Change the terms as you like; nothing runs yet.`, bad: false } }
    })
  }
  const create = async () => {
    if (busy) return
    if (!newDraft.name.trim()) { pushToast({ kind: 'error', msg: 'Name is required' }); return }
    const { d: ready, error } = settleDraft(newDraft)
    if (error) { setNewDraft(ready); pushToast({ kind: 'error', msg: `Not created. ${error}` }); return }
    setBusy('new')
    try { const { data } = await api.post('/searches', { ...toPayload(ready), ...(fromExample(ready) ? { active: false } : null) }); track('search_created', { mode: newDraft.search_mode }); setNewOpen(false); setNewDraft(NEW_DRAFT); load(); loadAux(); bumpCounts(); notePaused(data, 'created') }
    catch (e) { fail(e, 'Could not create this search') }
    finally { if (mounted.current) setBusy(null) }
  }
  const toggleActive = async (s) => {
    setMenuFor(null)
    // pausing/resuming changes what /health/entities counts, so the rail dot is
    // re-read too — loadAux() alone only updates this screen's own badge.
    try { await api.patch(`/searches/${s.id}`, { active: !s.active }); load(); loadAux(); bumpCounts() }
    catch (e) { fail(e, `Could not ${s.active ? 'pause' : 'resume'} “${s.name}”`) }
  }
  // “I have seen this, stop shouting” — the warning stays on the card, muted,
  // and /health/entities re-raises it by itself once a newer run fails.
  const acknowledge = async (s) => {
    try {
      await api.post(`/searches/${s.id}/acknowledge`)
      load(); loadAux(); bumpCounts()
      pushToast({ kind: 'success', msg: `“${s.name}” acknowledged — it stops counting until a later run fails` })
    } catch (e) { fail(e, `Could not acknowledge “${s.name}”`) }
  }
  const runNow = async (s) => {
    if (running[s.id] || configError(s)) return
    setRunning((m) => ({ ...m, [s.id]: true }))
    try { await api.post(`/searches/${s.id}/run`); track('search_run', { mode: s.search_mode }) } catch (e) {
      // The scheduled scrape is running: nothing was started, so drop the spinner.
      if (e.response?.data?.detail === 'scheduled_scrape_running') {
        pushToast({ kind: 'error', msg: 'The scheduled scrape is running — try again when it finishes' })
        setRunning((m) => { const n = { ...m }; delete n[s.id]; return n })
        return
      }
      // A paid Apify Test of this search is still running: nothing was started.
      if (e.response?.data?.detail === 'test_running') {
        pushToast({ kind: 'error', msg: e.response.data.message || `A Test of “${s.name}” is still running` })
        setRunning((m) => { const n = { ...m }; delete n[s.id]; return n })
        return
      }
      // Run all is on this search right now; it is not a run of this card, so no spinner.
      if (e.response?.data?.detail === 'search_running') {
        pushToast({ kind: 'progress', spin: false, msg: `“${s.name}” is being run by Run all right now. Its results appear here when that finishes` })
        setRunning((m) => { const n = { ...m }; delete n[s.id]; return n })
        return
      }
      // 409 means the run is genuinely in flight — keep the spinner, the
      // /monitor/active poll clears it when the run finishes.
      if (e.response?.status === 409) { pushToast({ kind: 'progress', msg: `“${s.name}” is already running` }); return }
      fail(e, `Could not start “${s.name}”`)
      setRunning((m) => { const n = { ...m }; delete n[s.id]; return n })
    }
  }
  const stopRun = async (s) => {
    if (stopping[s.id]) return
    setStopping((m) => ({ ...m, [s.id]: true }))
    setLive(`Stopping “${s.name}”.`)
    try { await api.post(`/searches/${s.id}/stop`) } catch (e) {
      setStopping((m) => { const n = { ...m }; delete n[s.id]; return n })
      if (e.response?.data?.detail === 'not_running') pushToast({ kind: 'progress', spin: false, msg: `“${s.name}” had already finished` })
      else fail(e, `Could not stop “${s.name}”`)
    }
  }
  // Pause or resume every ticked search, one request each. The ones that failed stay ticked and
  // say why on their card.
  const setPickedActive = async (active) => {
    const rows = searches.filter((s) => picked?.has(s.id) && !!s.active !== active)
    if (busy || !rows.length) return
    setBusy('picked'); setNotChanged({})
    const failed = {}
    for (const s of rows) {
      // eslint-disable-next-line no-await-in-loop
      try { await api.patch(`/searches/${s.id}`, { active }) } catch (e) { console.error(e); failed[s.id] = errText(e, 'the server did not answer') }
    }
    if (!mounted.current) return
    const left = rows.filter((s) => failed[s.id]).map((s) => `“${s.name}”`)
    const bad = left.length
    const verb = active ? 'Resumed' : 'Paused'
    setBusy(null); setNotChanged(failed)
    setPicked(bad ? new Set(Object.keys(failed)) : null)
    load(); loadAux(); bumpCounts()
    if (bad) pushToast({ kind: 'error', msg: `${verb} ${rows.length - bad} of ${rows.length} ${rows.length === 1 ? 'search' : 'searches'}. Not changed: ${left.slice(0, 3).join(', ')}${bad > 3 ? ` and ${bad - 3} more` : ''}. The reason is on the card` })
    else pushToast({ kind: 'success', msg: `${verb} ${rows.length === 1 ? `“${rows[0].name}”` : `${rows.length} searches`}` })
  }
  const askPickedActive = (active) => {
    const paid = searches.filter((s) => active && picked?.has(s.id) && !s.active && isPaid(s))
    if (!paid.length) { setPickedActive(active); return }
    setConfirm({
      title: 'Resume paid searches too?', label: 'Resume',
      body: `Apify bills your account for every run of ${paid.map((s) => `“${s.name}”`).join(', ')}.`,
      onConfirm: () => { setConfirm(null); setPickedActive(active) },
    })
  }
  const togglePick = (id) => setPicked((p) => { const n = new Set(p); if (!n.delete(id)) n.add(id); return n })
  // The styled dialog every other v2 destructive action uses.
  const remove = (s) => {
    setMenuFor(null)
    setConfirm({
      title: `Delete “${s.name}”?`, body: 'Jobs this search already found are kept.', label: 'Delete', danger: true,
      onConfirm: async () => {
        setConfirm(null)
        try { await api.delete(`/searches/${s.id}`); load(); loadAux(); bumpCounts(); pushToast({ kind: 'success', msg: `“${s.name}” deleted` }) } catch (e) { fail(e, `Could not delete “${s.name}”`) }
      },
    })
  }
  const duplicate = async (s) => {
    setMenuFor(null)
    // a new search refuses a résumé that was deleted since
    const picks = (s.selected_resume_ids || []).filter((id) => id === 'persona' || resumes.some((r) => r.id === id))
    try { const { data } = await api.post('/searches', { ...toPayload(draftOf(s)), selected_resume_ids: picks, name: `${s.name} (copy)`, ...(s.active ? null : { active: false }) }); load(); loadAux(); bumpCounts(); notePaused(data, 'created') } catch (e) { fail(e, `Could not duplicate “${s.name}”`) }
  }

  // Every landing point goes through here, so the outcome is both shown and parked.
  // The list is read again: a board that refused the Test is now left alone, and the cards say so.
  const landTest = useCallback((id, t) => { setTest(t); writeTestRec({ id, ...t }); load() }, [load])
  // Every preview path reports failure as {"error": …} with HTTP 200 — without this
  // the modal renders the data branch and claims "No results returned." on a real error.
  // A Test of several terms that failed everywhere still says how each request went.
  const settleTest = useCallback((id, name, data) => landTest(id, data?.error ? { name, error: data.error, ...(data.query_breakdown ? { data } : null) } : { name, data }), [landTest])
  const pollTest = useCallback(async (id, name, runId) => {
    // 8 minutes: a Test of several terms stops asking after 4.5, and its last request may be slow.
    for (let i = 0; i < 160; i++) {
      // eslint-disable-next-line no-await-in-loop
      await new Promise((r) => setTimeout(r, 3000))
      if (!mounted.current) return
      try {
        // eslint-disable-next-line no-await-in-loop
        const p = await api.get(`/searches/test-result/${runId}`, { timeout: 10000 })
        if (p.status === 200) { settleTest(id, name, p.data); setTestingId(null); return }
      } catch (err) {
        if (err.response?.status === 404) { landTest(id, { name, error: 'Test run expired or not found' }); setTestingId(null); return }
      }
    }
    landTest(id, { name, error: 'Test timed out after 8 minutes — check Stats › Run History' })
    if (mounted.current) setTestingId(null)
  }, [landTest, settleTest])

  // On mount, pick a Test back up: its result if it already landed, its poll if
  // the backend is still working on it.
  useEffect(() => {
    const rec = readTestRec()
    if (!rec) return
    if (rec.data || rec.error) { setTest({ name: rec.name, data: rec.data, error: rec.error }); return }
    if (rec.runId && rec.id) { setTestingId(rec.id); setTestTab('all'); pollTest(rec.id, rec.name, rec.runId) }
  }, [pollTest])

  // An Apify Test is a paid run: name the cost and ask first (the other modes test for free).
  const askTest = (s) => {
    if (testingId) return
    if (s.search_mode !== 'apify') { runTest(s); return }
    setMenuFor(null)
    const keys = (s.sources || []).filter((k) => apifyBoards.some((b) => b.value === k))
    const { est, max } = testCost(apifyBoards, keys)
    const per = (apifyBoards[0] && apifyBoards[0].preview_limit) || 20
    const names = keys.map((k) => boardLabel(apifyBoards, k)).join(', ')
    setConfirm({
      title: `Run a paid test of “${s.name}”?`,
      body: max > 0
        ? `Apify bills this test: up to ${per} jobs from each of ${keys.length} board${keys.length === 1 ? '' : 's'} (${names}). Estimated cost ${usd(est)}; each run carries a spend cap, ${usd(max)} at most in all. Nothing is saved.`
        : `Apify bills this test: up to ${per} jobs from each board. Nothing is saved.`,
      label: 'Run paid test',
      onConfirm: () => { setConfirm(null); runTest(s) },
    })
  }
  const runTest = async (s) => {
    if (testingId || configError(s)) return               // one Test at a time
    setMenuFor(null); setTestingId(s.id); setTestTab('all')
    track('search_tested', { mode: s.search_mode })
    writeTestRec({ id: s.id, name: s.name })    // in flight, no run id yet (the inline modes never get one)
    try {
      const res = await api.post(`/searches/${s.id}/test`, null, { timeout: 30000 })
      if (res.status === 202 && res.data?.run_id) {
        writeTestRec({ id: s.id, name: s.name, runId: res.data.run_id })
        await pollTest(s.id, s.name, res.data.run_id)
        return
      }
      settleTest(s.id, s.name, res.data)
    } catch (e) {
      // This search's Test is already running (another tab, a double click): the backend
      // hands back that run instead of starting a second (for Apify, paid) one — follow it.
      const busy = e.response?.status === 409 && e.response.data?.detail === 'test_running' && e.response.data.run_id
      if (busy) {
        writeTestRec({ id: s.id, name: s.name, runId: busy })
        await pollTest(s.id, s.name, busy)
        return
      }
      landTest(s.id, { name: s.name, error: e.response?.data?.message || errText(e, e.message) })
    }
    if (mounted.current) setTestingId(null)
  }

  // [[category, searches]]: one unnamed section while no search has a category
  const sections = useMemo(() => {
    if (!searches.some((s) => s.category)) return [[null, searches]]
    const by = new Map()
    searches.forEach((s) => by.set(s.category || '', [...(by.get(s.category || '') || []), s]))
    return [...by].sort(([a], [b]) => !a - !b)
  }, [searches])

  return (
    <div style={{ position: 'relative', flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
      {/* header */}
      <HeaderRow as="header" variant="screen" line="none" align="flex-end" style={{ gap: 18 }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 3, minWidth: 0 }}>
          <PageTitle>Searches</PageTitle>
          <span style={{ fontSize: 13, lineHeight: '20px', color: 'var(--muted)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', ...subStyle }}>{countLine}</span>
        </div>
        <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 10 }}>
          <CopyFrom kind="searches" pushToast={pushToast} onCloned={async (row) => {
            await load(); loadAux(); bumpCounts(); notePaused(row, 'was copied')   // R30 I-04
            setNewOpen(false); setMenuFor(null); setEditing(row.id); setDraft(draftOf(row))
          }} />
          {searches.length > 1 && (
            <Button variant="secondary" onClick={() => { setPicked((p) => (p ? null : new Set())); setEditing(null); setMenuFor(null); setNotChanged({}) }}
              title={picked ? 'Leave selection' : 'Tick several searches to pause or resume them together'}>{picked ? 'Done' : 'Select'}</Button>
          )}
          <Button onClick={() => { setNewOpen((v) => !v); setEditing(null); setMenuFor(null); setPicked(null) }}>+ New search</Button>
        </div>
      </HeaderRow>
      {/* the design draws the rule inset by 30px on both sides, not full-bleed */}
      <Rule tone="line" style={{ flex: '0 0 auto', margin: '0 30px' }} />

      <div role="status"><VisuallyHidden>{live}</VisuallyHidden></div>
      {/* body */}
      <div className="v2-scroll" style={{ flex: 1, overflow: 'auto', minHeight: 0, padding: picked ? '14px 30px 70px' : '14px 30px 24px', display: 'flex', flexDirection: 'column', gap: 8 }}>
        {/* new search card */}
        {newOpen && (
          <Card style={{ padding: 0, borderColor: 'var(--accent)', display: 'flex', flexDirection: 'column' }}>
            <HeaderRow pad="11px 16px" soft align="center" style={{ gap: 10 }}>
              <Heading strong size={15.5}>New search</Heading>
              <Helper>pick a mode — the fields below follow it</Helper>
              {newDraft.search_mode === 'keyword' && (
                <span style={{ position: 'relative', marginLeft: 'auto' }} onClick={(e) => e.stopPropagation()}
                  onKeyDown={(e) => { if (e.key === 'Escape' && examples) { e.stopPropagation(); setExamples(false) } }}>
                  <Pill size="sm" onClick={() => setExamples((v) => !v)} ariaExpanded={examples} ariaHaspopup="menu"
                    title="Fill in example terms you can change. Nothing is saved until you create the search.">Start from an example ▾</Pill>
                  {examples && (
                    <Menu ariaLabel="Examples" onDismiss={() => setExamples(false)} style={{ position: 'absolute', top: '100%', right: 0, zIndex: 40, marginTop: 4, width: 330 }}>
                      {EXAMPLES.map((x) => <MenuItem key={x.key} hint={x.hint} onClick={() => applyExample(x)}>{x.label}</MenuItem>)}
                    </Menu>
                  )}
                </span>
              )}
            </HeaderRow>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 12, padding: '14px 16px', background: 'var(--recessed)', borderBottomLeftRadius: 8, borderBottomRightRadius: 8 }}>
              <ConfigForm d={newDraft} resumes={resumes} personaPopulated={personaPopulated} set={(p) => setNewDraft((x) => ({ ...x, ...p }))} />
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, paddingTop: 12, borderTop: '1px solid var(--line-soft)' }}>
                <Helper>{newDraft.search_mode === 'apify' ? 'Starts paused: resume it on its card when the boards look right' : needsKey(newDraft.search_mode) ? 'Starts paused: save your key in Settings, run a Test, then resume it' : fromExample(newDraft) ? 'Made from an example, so it starts paused: Test it, then press Paused on its card to start it' : 'Runs at the next scheduled scrape after you create it'}</Helper>
                <Button variant="secondary" size="sm" onClick={() => { setNewOpen(false); setNewDraft(NEW_DRAFT) }} style={{ marginLeft: 'auto' }}>Cancel</Button>
                <Button size="sm" onClick={create} busy={busy === 'new'}>{busy === 'new' ? 'Creating…' : 'Create search'}</Button>
              </div>
            </div>
          </Card>
        )}

        {/* cards, under a heading per category once one is set; the served order holds inside each */}
        {sections.map(([category, rows]) => <React.Fragment key={category ?? ''}>
        {category !== null && (
          <div role="heading" aria-level={2} style={{ display: 'flex', alignItems: 'baseline', gap: 8, padding: '8px 2px 0' }}>
            <Label size="lg">{category || 'No category'}</Label><Helper size="xs">{rows.length}</Helper>
          </div>
        )}
        {rows.map((s) => {
          const warn = warnOf(s)
          const ext = isExt(s.search_mode)
          const spin = !!running[s.id]
          const [badge, badgeCls] = modeBadge(s.search_mode)
          const depth = s.auto_scoring_depth || 'off'
          const dep = DEPTHS.find((x) => x.id === depth)
          const isOpen = editing === s.id
          const testBlocked = !!testingId && testingId !== s.id
          const mutedWarn = mutedWarnOf(s)
          const lastWarn = (warn || mutedWarn) && `${warn || mutedWarn}${s.last_run_stopped ? ' · last run stopped' : ''}`
          const cfgErr = configError(s)
          const waitingRun = running[s.id] === 'waiting'
          const cooling = s.cooldowns || []
          const testingGroup = testingId === s.id && isGroup(s)
          const summary = stopping[s.id] ? 'stopping. The request being answered now has to finish first.'
            : waitingRun ? 'queued. Another scrape is running; this one starts when it finishes.'
            : spin ? 'running now. Results appear in the Job Feed as they are found.'
            : testingGroup ? 'testing now. Several terms can take a few minutes; the result opens here. Nothing is saved.' : (cfgErr || lastWarn || summaryOf(s, apifyBoards) + directRate(s))
          const summaryFg = spin || testingGroup ? 'var(--accent)' : (cfgErr || warn) ? 'var(--warn)' : 'var(--muted)'
          return (
            /* Same card hover as Résumés/Cover Letters, suppressed while open; a warned
               card keeps its amber edge — .v2-bd-warn comes later in theme.css so it wins over .v2-card. */
            <Card key={s.id} className={isOpen ? undefined : warn ? 'v2-card v2-bd-warn' : 'v2-card'}
              style={{ padding: 0, ...(warn ? { borderColor: 'var(--warn-line)' } : isOpen ? { borderColor: 'var(--accent)' } : null), display: 'flex', flexDirection: 'column' }}>
              {/* summary row */}
              <div onClick={() => (picked ? togglePick(s.id) : openEdit(s))} style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '11px 16px', cursor: 'pointer' }}>
                {picked && (
                  <span onClick={(e) => e.stopPropagation()} style={{ flex: '0 0 auto', display: 'flex' }}>
                    <Check checked={picked.has(s.id)} ariaLabel={`Select “${s.name}”`} onChange={() => togglePick(s.id)} style={{ padding: 5, margin: -5 }} />
                  </span>
                )}
                {warn && <span title={`Needs attention — ${warn}`} style={{ flex: '0 0 auto', fontSize: 11, color: 'var(--warn)' }}>▲</span>}
                <div style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', gap: 3 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0 }}>
                    {/* Card's integer height comes from `Heading strong`'s own pinned line-height. */}
                    {/* the name is the only thing that may yield: `0 1 auto` +
                        minWidth 0 is what a flex item with overflow:hidden already
                        resolves to, written out so a wider face (Plex) cannot push
                        the badge instead of ellipsing the name — same geometry in
                        the default theme, the pattern Companies' name cell uses. */}
                    <Heading strong size={15.5} style={{ flex: '0 1 auto', minWidth: 0, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{s.name}</Heading>
                    <span className={badgeCls} style={{ flex: '0 0 auto', fontFamily: 'var(--mono)', fontSize: 9.5, letterSpacing: '.05em', padding: '2px 8px', borderRadius: 'var(--radius-control)', whiteSpace: 'nowrap' }}>{badge}</span>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 9, minWidth: 0 }}>
                    <span title={isGroup(s) && !spin && !warn ? `${summary}\n${groupTerms(s).map((t) => `${t.term}${t.enabled ? '' : ' (off)'}`).join('\n')}` : summary} style={{ flex: '0 1 auto', minWidth: 0, fontSize: 11.5, lineHeight: '17px', color: summaryFg, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{summary}</span>
                    {warn && !ext && (
                      /* ui: keep — muted 11 inline action, not the Link signature (accent 11.5/500); matches the summary line's 17px row rhythm. */
                      <span onClick={(e) => { e.stopPropagation(); acknowledge(s) }} {...kb(() => acknowledge(s))} className="v2-hover-accent-text"
                        title="Stop counting this search as needing attention. The warning stays here; a run that fails after this raises it again."
                        style={{ flex: '0 0 auto', fontSize: 11, lineHeight: '17px', color: 'var(--muted)', cursor: 'pointer' }}>Acknowledge</span>
                    )}
                  </div>
                  {!isOpen && cooling.map((c) => <Helper key={c.source} style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }} title={cooldownText(c)}>◷ {cooldownText(c)}</Helper>)}
                  {notChanged[s.id] && <Helper style={{ color: 'var(--bad)' }}>Still {s.active ? 'active' : 'paused'}: {notChanged[s.id]}</Helper>}
                </div>
                {depth !== 'off' && (
                  <Label title={depth === 'full'
                    ? 'Full — every new result gets a score plus the full report with keywords and requirements'
                    : 'Light: each new job gets a score. Open the job to generate a full report.'}
                    style={{ flex: '0 0 auto', display: 'flex', alignItems: 'center', gap: 5, cursor: 'help' }}>
                    {/* the same discs the Segmented cells draw — DEPTHS.dots is a count */}
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 2 }}>
                      {Array.from({ length: dep?.dots || 0 }, (_, k) => <Dot key={k} tone="seg-on" size={6} />)}
                    </span>{dep?.label}
                  </Label>
                )}
                {/* fixed width so Active matches Paused and both sit on one vertical axis */}
                {/* round 7 #16: `xs`, matching Run/Test in the same row */}
                <Pill size="xs" on={s.active} onClick={(e) => { e.stopPropagation(); toggleActive(s) }}
                  title={ext ? (s.active ? 'Pause — captured jobs stop importing' : 'Resume importing captured jobs') : (s.active ? 'Pause. Removed from the schedule, settings kept.' : 'Resume the schedule')}
                  style={{ flex: '0 0 62px' }}>
                  {s.active ? 'Active' : 'Paused'}
                </Pill>
                {ext ? (
                  <span title="Jobs arrive from the browser extension — there is nothing to run or test"
                    style={{ flex: '0 0 169px', marginLeft: -11, display: 'flex', justifyContent: 'flex-end', alignItems: 'center', fontSize: 11, color: 'var(--muted)', whiteSpace: 'nowrap', cursor: 'help' }}>extension • passive capture</span>
                ) : (
                  <span style={{ flex: '0 0 169px', marginLeft: -11, display: 'flex', justifyContent: 'flex-end', gap: 3, position: 'relative' }} onClick={(e) => e.stopPropagation()}>
                    {/* ui: keep — running-state box: these 25px pills are padded 0 9, and the running "Running" pill was measured at that width; canonical 0 10 would widen it 2px. */}
                    <Pill size="xs" line="inherit" disabled={!!cfgErr} onClick={() => runNow(s)}
                      title={cfgErr || (running[s.id] === 'waiting' ? 'Queued: another scrape is running, this one starts when it finishes' : spin ? 'Run in progress — the summary line updates when it finishes' : `Run ${s.name} now, outside the schedule`)}
                      style={{ padding: '0 9px', ...(spin ? { color: 'var(--pill-busy-ink)' } : null) }}>
                      {spin ? <Spinner /> : <span style={{ fontSize: 11 }}>↻</span>}
                      {running[s.id] === 'waiting' ? 'Waiting' : spin ? 'Running' : 'Run'}
                    </Pill>
                    {/* ui: keep — running-state box: 0 9 like its twin above, so the spinner branch keeps the width it was measured at. */}
                    {spin ? (
                      <Pill size="xs" line="inherit" onClick={() => stopRun(s)} disabled={!!stopping[s.id]} ariaLabel={`Stop ${s.name}`}
                        title={s.search_mode === 'keyword' ? 'Ask no more boards and keep the jobs already fetched'
                          : `Stop this run. Nothing from it is saved${isPaid(s) ? ', and the results Apify has already billed are lost' : ''}.`}
                        style={{ padding: '0 9px' }}>Stop</Pill>
                    ) : isTestable(s.search_mode) && (
                      <Pill size="xs" line="inherit" disabled={testBlocked || !!cfgErr} onClick={() => askTest(s)}
                        title={cfgErr || (testBlocked ? 'A test is already running' : 'Preview run. Shows results and why each job was kept or filtered. Saves nothing.')}
                        style={{ padding: '0 9px' }}>
                        {testingId === s.id ? <Spinner /> : <FlaskGlyph size={11} />}Test
                      </Pill>
                    )}
                    <IconButton size={25} line="inherit" on={menuFor === s.id}
                      onClick={() => setMenuFor(menuFor === s.id ? null : s.id)}
                      title="More actions" ariaExpanded={menuFor === s.id} ariaHaspopup="menu">⋯</IconButton>
                    {menuFor === s.id && (
                      <Menu ariaLabel={`${s.name} actions`} onDismiss={() => setMenuFor(null)} style={{ position: 'absolute', top: '100%', right: 0, zIndex: 40, marginTop: 4, width: 236, textAlign: 'left' }}>
                        {[['✎', 'Edit search', () => openEdit(s)],
                          ['☰', 'View results in feed', () => navigate(`/feed?search=${s.id}`)],
                          [<CopyGlyph key="dup" />, 'Duplicate', () => duplicate(s)]].map(([g, label, act]) => (
                          <MenuItem key={label} icon={g} onClick={act}>{label}</MenuItem>
                        ))}
                        <MenuItem danger icon="✕" onClick={() => remove(s)}>Delete search</MenuItem>
                      </Menu>
                    )}
                  </span>
                )}
              </div>

              {/* inline edit form */}
              {isOpen && draft && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12, padding: '14px 16px', borderTop: '1px solid var(--line-soft)', background: 'var(--recessed)', borderBottomLeftRadius: 8, borderBottomRightRadius: 8 }} onClick={(e) => e.stopPropagation()}>
                  <LastRun s={s} />
                  <ConfigForm d={draft} resumes={resumes} personaPopulated={personaPopulated} set={(p) => setDraft((x) => ({ ...x, ...p }))} />
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, paddingTop: 12, borderTop: '1px solid var(--line-soft)' }}>
                    <Helper>Changes apply from the next run. Run and Test use the saved settings</Helper>
                    <Button variant="secondary" size="sm" onClick={() => setEditing(null)} style={{ marginLeft: 'auto' }}>Cancel</Button>
                    <Button size="sm" onClick={() => save(s)} busy={busy === s.id}>{busy === s.id ? 'Saving…' : 'Save changes'}</Button>
                  </div>
                </div>
              )}
            </Card>
          )
        })}
        </React.Fragment>)}

        {/* Error state is shown separately, or a failed GET reads as an empty
            database and the empty state flashes before the first response lands. */}
        {/* No "Loading searches…" row — the scroller keeps its box and cards draw
            once with warning edges already on. */}
        {ready && loadErr && searches.length === 0 && (
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6, padding: '44px 30px' }}>
            <span style={{ fontSize: 13, color: 'var(--bad)' }}>Couldn’t load your searches</span>
            <Helper>{loadErr}</Helper>
            <Link onClick={() => setReload((n) => n + 1)} style={{ paddingTop: 2 }}>Try again</Link>
          </div>
        )}
        {ready && !loadErr && searches.length === 0 && !newOpen && (
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6, padding: '44px 30px' }}>
            <span style={{ fontSize: 13, color: 'var(--text-2)' }}>No searches yet</span>
            <Helper>Create one to add jobs to the Job Feed on a schedule.</Helper>
            <Link onClick={() => setNewOpen(true)} style={{ paddingTop: 2 }}>+ New search</Link>
          </div>
        )}
      </div>

      {/* on the left: the toasts, which report on it, are on the right */}
      {picked && (
        <div style={{ position: 'absolute', left: 0, right: 0, bottom: 14, zIndex: 25, display: 'flex', padding: '0 30px', pointerEvents: 'none' }}>
          {/* ui: keep — the bulk bar of the Feed and Applications: a pill-shaped *bar* on --rail with --shadow-pop */}
          <div role="toolbar" aria-label="Selected searches" className="v2-bulkbar" style={{ pointerEvents: 'auto', display: 'flex', alignItems: 'center', gap: 6, padding: '7px 8px 7px 14px', background: 'var(--rail)', borderRadius: 'var(--radius-control)', boxShadow: 'var(--shadow-pop)' }}>
            <span role="status" style={{ fontSize: 12, color: 'var(--rail-ink)', fontWeight: 600, whiteSpace: 'nowrap' }}>{picked.size} selected</span>
            <div className="v2-bulksep" style={{ width: 1, height: 16, background: 'var(--on-rail-sep)', margin: '0 3px' }} />
            {[['Select all', () => setPicked(new Set(searches.map((s) => s.id))), searches.length - picked.size],
              ['Pause', () => askPickedActive(false), searches.filter((s) => picked.has(s.id) && s.active).length],
              ['Resume', () => askPickedActive(true), searches.filter((s) => picked.has(s.id) && !s.active).length]].map(([label, act, n]) => {
              const off = !n || busy === 'picked'
              /* ui: keep — RAIL_BTN controls (--rail-ink on --on-rail-line); the Pill tokens are for light surfaces */
              return <div key={label} {...(off ? { role: 'button', 'aria-disabled': true } : { onClick: act, ...kb(act) })} className={off ? undefined : 'v2-onrail v2-ctl'} style={{ ...RAIL_BTN, ...(off ? { opacity: 0.4, cursor: 'default' } : null) }}>{label}</div>
            })}
          </div>
        </div>
      )}
      {test && <TestModal test={test} tab={testTab} setTab={setTestTab} onClose={() => { setTest(null); writeTestRec(null) }} />}
      {confirm && <ConfirmDialog {...confirm} onCancel={() => setConfirm(null)} />}
      <ToastStack toasts={toasts} onClose={dismissToast} />
    </div>
  )
}

// ui: keep — on-rail controls of the bulk bar, as in Applications.jsx and JobFeed.jsx
const RAIL_BTN = {
  height: 27, padding: '0 11px', border: '1px solid var(--on-rail-line)', borderRadius: 'var(--radius-control)',
  display: 'flex', alignItems: 'center', fontSize: 11.5, lineHeight: 'var(--ctl-line)', color: 'var(--rail-ink)', cursor: 'pointer',
}

// ── the last run, on top of the open editor ──────────────────────────────────
// Boards that are being left alone, and how a run of several terms went. Nothing to show for a
// search that never ran as a group and has no board waiting.
function LastRun({ s }) {
  const b = s.last_query_breakdown
  const cooling = s.cooldowns || []
  const [open, setOpen] = useState(() => hasTrouble(b))
  const boards = (s.sources || []).filter((x) => x !== 'direct')
  if (!b && !cooling.length) return null
  return (
    <>
      {cooling.length > 0 && (
        <Notice glyph="◷">
          {cooling.map((c) => <span key={c.source} style={{ fontSize: 12.5, lineHeight: '18px', color: 'var(--text)' }}>{cooldownText(c)}.</span>)}
          <Helper>{s.search_mode !== 'keyword' || boards.every((x) => cooling.some((c) => c.source === x))
            ? 'A run before then finds nothing new. Asking starts again on its own after that.'
            : 'The other boards are still searched. Asking starts again on its own after that.'}</Helper>
        </Notice>
      )}
      {b && (
        <Card style={{ padding: '10px 12px', display: 'flex', flexDirection: 'column', gap: 6 }}>
          <SectionHead open={open} onToggle={() => setOpen((v) => !v)} count={ago(s.last_run_at)}>Last run by term</SectionHead>
          <TotalsLine b={b} />
          {open && <><QueryTable b={b} style={{ borderTop: '1px solid var(--line-soft)' }} /><QueryNotes notes={b.notes} /></>}
        </Card>
      )}
    </>
  )
}

// ── test-run modal ───────────────────────────────────────────────────────────
function TestModal({ test, tab, setTab, onClose }) {
  const apifyBoards = useApifyBoards()
  const d = test.data || {}
  const jobs = d.jobs || []
  const kept = jobs.filter((j) => j.kept)
  const filtered = jobs.filter((j) => !j.kept)
  const rows = tab === 'kept' ? kept : tab === 'filtered' ? filtered : jobs
  const cfg = d.config || {}
  const byTerm = d.query_breakdown          // a Test of several terms
  // Give the focus back to where the Test was started from.
  useEffect(() => { const from = document.activeElement; return () => from?.focus?.() }, [])
  // Footer arithmetic: `body_excluded_count` is the number the run would store as
  // `ignored`; the rest of the drops are the two title/company layers.
  const nRaw = d.raw_count ?? jobs.length
  const nKept = d.after_filter ?? kept.length
  const nBodyExcluded = d.body_excluded_count ?? 0
  const nBodyUnchecked = d.body_unchecked_count ?? 0
  // Global title-exclude list is a third filtering layer the run applies —
  // broken out here the same way Companies does it.
  const nGlobalExcluded = d.global_excluded_count ?? 0
  const nPassSearch = typeof d.after_search_filter === 'number' ? d.after_search_filter : null
  const nTitleFiltered = Math.max(0, nRaw - nKept - nBodyExcluded - nGlobalExcluded)
  const globalOut = (j) => Array.isArray(j.global_excluded_by) && j.global_excluded_by.length > 0
  // a kept row the scan couldn't run on (no description in the preview)
  const needsDesc = (j) => (d.body_phrase_count ?? 0) > 0 && j.body_checked === false && !j.body_excluded_by
  // the backend calls this `source_breakdown` on every preview path
  // (routes_searches.py:391/:621, jobright.py:730, freehire.py:330,
  // linkedin_personal.py:1123); `by_source` never existed.
  const bySource = d.source_breakdown || d.by_source || {}
  // {board: text} for each board that failed; only the keyword preview sends it.
  const srcErrors = Object.entries(d.source_errors || {})
  // Apify boards are keyed `apify_<board>`; the chip names them by their label
  const srcName = (k) => (k.startsWith('apify_') ? boardLabel(apifyBoards, k) : k)
  // per-board chip colours from the design: linkedin blue, indeed plum, zip amber, google red
  const srcChip = (k) => {
    if (k.startsWith('apify_')) return { className: 'sm-apify' }
    if (k === 'linkedin') return { className: 'sm-keyword' }
    if (k === 'indeed') return { className: 'sm-lipersonal' }
    if (k.startsWith('zip')) return { style: { background: 'var(--warn-soft)', color: 'var(--warn)' } }
    if (k === 'google') return { style: { background: 'var(--bad-soft)', color: 'var(--bad)' } }
    return { className: 'sm-extension' }
  }

  // params strip — mode aware (v1 rendered freehire through the keyword branch)
  const params = []
  if (cfg.mode === 'jobright') {
    params.push(cfg.search_term ? `“${cfg.search_term}”` : 'AI recommendations', `${cfg.results_wanted || 100} wanted`)
  } else if (cfg.mode === 'linkedin_personal') {
    params.push(`Collections: ${(cfg.collections || cfg.sources || []).join(', ')}`)
  } else if (cfg.mode === 'levels_fyi') {
    params.push(short(cfg.url || cfg.direct_url, 70))
  } else if (cfg.mode === 'apify') {
    params.push(`Boards: ${(cfg.sources || []).map((k) => boardLabel(apifyBoards, k)).join(', ')}`, `${cfg.results_wanted} per board max`)
  } else if (cfg.mode === 'freehire') {
    if (cfg.search_term) params.push(`“${cfg.search_term}”`)
    if (cfg.direct_url) params.push(short(cfg.direct_url, 60))
    if (cfg.results_wanted) params.push(`${cfg.results_wanted} wanted`)
  } else if (cfg.mode === 'caribbeanjobs') {
    if (cfg.search_term) params.push(`“${cfg.search_term}”`)
    if (cfg.direct_url) params.push(short(cfg.direct_url, 60))
    if (cfg.results_wanted) params.push(`${cfg.results_wanted} wanted`)
  } else if (cfg.mode === 'remote_rocketship') {
    params.push('Remote Rocketship search', `${cfg.results_wanted} wanted`)
  } else if (cfg.mode === 'hiring_cafe') {
    params.push('hiring.cafe search', `${cfg.results_wanted} wanted`)
  } else if (cfg.mode === 'usajobs') {
    params.push(...[cfg.location, ...usajobsBits(cfg.source_options), `${cfg.results_wanted} wanted`].filter(Boolean))
  } else if (cfg.mode === 'trulyremote') {
    params.push('worldwide remote')
    if (cfg.results_wanted) params.push(`${cfg.results_wanted} new per run`)
  } else if (cfg.mode === 'creative') {
    params.push(`Boards: ${(cfg.sources || []).map(creativeLabel).join(', ')}`, `${cfg.results_wanted} per board max`)
  } else {
    if (byTerm) params.push(count((cfg.search_terms || []).length, 'term'), (cfg.job_types || []).map(jobTypeLabel).join(', '))
    if (cfg.location) params.push(cfg.location)
    if (cfg.is_remote === true) params.push('remote only')
    if (cfg.is_remote === false) params.push('on-site only')
    if (cfg.hours_old) params.push(`${cfg.hours_old}h`)
    if (cfg.results_wanted) params.push(byTerm ? `${cfg.results_wanted} per term and board` : `${cfg.results_wanted} wanted`)
  }

  return (
    // ModalPanel brings Escape handling and pixel-snap; the scrim click already closes it.
    <ModalPanel width={980} title={`Test run — ${test.name}`} onClose={onClose} zIndex={60} trapFocus style={{ maxWidth: 'calc(100vw - 32px)', maxHeight: 'min(660px, calc(100vh - 32px))', overflow: 'hidden' }}>
        <HeaderRow variant="compact" align="center" style={{ gap: 10 }}>
          <Heading size={18} className="v2-dialogtitle" style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>Test run — {test.name}</Heading>
          <Helper style={{ flex: '0 0 auto' }}>preview run · saves nothing</Helper>
          <IconButton onClick={onClose} title="Close" style={{ marginLeft: 'auto' }}>✕</IconButton>
        </HeaderRow>

        {test.error ? (
          <>
            <div role="alert" style={{ padding: 22, fontSize: 12.5, color: 'var(--bad)' }}>{test.error}</div>
            {byTerm && <div style={{ padding: '0 22px 22px', display: 'flex', flexDirection: 'column', gap: 8, minHeight: 0 }}><QueryTable b={byTerm} preview maxHeight={400} /><QueryNotes notes={byTerm.notes} /></div>}
          </>
        ) : (
          <>
            <HeaderRow pad="9px 22px" soft bg="page" align="center" style={{ flexWrap: 'wrap', fontSize: 11, color: 'var(--text-2)' }}>
              {cfg.search_term && !byTerm && cfg.mode !== 'jobright' && cfg.mode !== 'freehire' && cfg.mode !== 'caribbeanjobs' && (
                <span>Term <span style={{ fontFamily: 'var(--mono)', background: 'var(--surface-2)', padding: '1px 5px', borderRadius: 'var(--radius-inline)' }}>“{cfg.search_term}”</span></span>
              )}
              <span>{params.join(' · ')}</span>
              <span style={{ marginLeft: 'auto', display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                {Object.entries(bySource).map(([k, v]) => {
                  const c = srcChip(k)
                  /* ui: keep — mono source badge on the cc- / sm- hue taxonomy (colour from `c.className`/`c.style`, which an inline Tag tone would beat). */
                  return <span key={k} className={c.className} style={{ fontFamily: 'var(--mono)', fontSize: 10, padding: '1px 7px', borderRadius: 'var(--radius-control)', ...(c.style || {}) }}>{srcName(k)} {v}</span>
                })}
              </span>
            </HeaderRow>

            {srcErrors.length > 0 && (
              <HeaderRow pad="7px 22px" soft align="center" style={{ flexWrap: 'wrap', gap: 12, fontSize: 11, color: 'var(--bad)' }}>
                {srcErrors.map(([k, e]) => (
                  <span key={k}><span style={{ fontFamily: 'var(--mono)' }}>{srcName(k)}</span> {notAsked(e) ? 'was not asked' : 'failed'}: {localTimes(e)}</span>
                ))}
              </HeaderRow>
            )}

            {/* A preview that read only some detail pages (caribbeanjobs) says which. */}
            {d.preview_note && (
              <HeaderRow pad="7px 22px" soft align="center">
                <Helper>{d.preview_note}</Helper>
              </HeaderRow>
            )}
            {byTerm && <HeaderRow pad="7px 22px" soft align="center"><TotalsLine b={byTerm} preview /></HeaderRow>}

            <HeaderRow pad="9px 22px" soft style={{ gap: 6 }}>
              {[['all', `All (${jobs.length})`], ['kept', `Kept (${kept.length})`], ['filtered', `Filtered (${filtered.length})`], ...(byTerm ? [['terms', `By term (${byTerm.totals?.terms || 0})`]] : [])].map(([id, label]) => {
                const on = tab === id
                return (
                  <Pill key={id} size="sm" on={on} onClick={() => setTab(id)}>{label}</Pill>
                )
              })}
            </HeaderRow>

            {byTerm && tab === 'terms' ? (
              <div style={{ flex: 1, minHeight: 0, overflow: 'auto', padding: '10px 12px', display: 'flex', flexDirection: 'column', gap: 6 }}>
                <QueryTable b={byTerm} preview maxHeight="none" />
                <div style={{ padding: '0 10px', display: 'flex', flexDirection: 'column', gap: 3 }}><QueryNotes notes={byTerm.notes} /></div>
              </div>
            ) : (
            <div className="v2-scroll" tabIndex={0} role="region" aria-label="Jobs found" style={{ flex: 1, overflow: 'auto', minHeight: 0 }}>
              <TableHead style={{ position: 'sticky', top: 0, zIndex: 2 }}>
                <span style={{ flex: '0 0 80px' }}>Source</span>
                <span style={{ flex: 1.3, minWidth: 0 }}>Company</span>
                <span style={{ flex: 2, minWidth: 0 }}>Title</span>
                <span style={{ flex: '0 0 116px' }}>Location</span>
                <span style={{ flex: '0 0 120px', textAlign: 'right' }}>Salary</span>
                <span style={{ flex: '0 0 44px', textAlign: 'center' }} title="Description scraped">Desc</span>
                <span style={{ flex: '0 0 66px', textAlign: 'right' }}>Status</span>
              </TableHead>
              {rows.map((j, i) => {
                const ok = !!j.kept
                const hasDesc = !!(j.desc_length || j.description_length || j.has_description)
                return (
                  <div key={i} style={{ display: 'flex', alignItems: 'center', minHeight: 34, padding: '2px 22px', borderBottom: '1px solid var(--line-soft)', background: ok ? 'transparent' : 'var(--bad-faint)' }}>
                    <Helper size="xs" mono style={{ flex: '0 0 80px' }}>{j.source}</Helper>
                    <span title={j.company} style={{ flex: 1.3, minWidth: 0, fontSize: 12, color: 'var(--text-2)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', paddingRight: 8 }}>{j.company}</span>
                    {/* A preview row can arrive with url: null — render the title as text, not a dead link. */}
                    {/* Filter reason is the point of the Filtered tab; render it under the title
                        instead of only in the OUT chip's hover tooltip. */}
                    <span style={{ flex: 2, minWidth: 0, display: 'flex', flexDirection: 'column', gap: 1, paddingRight: 8 }}>
                      {webLink(j.url)
                        ? <a href={webLink(j.url)} target="_blank" rel="noopener noreferrer" title={j.title} style={{ minWidth: 0, fontSize: 12, lineHeight: '17px', color: ok ? 'var(--text)' : 'var(--muted)', textDecoration: ok ? 'none' : 'line-through', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{j.title}</a>
                        : <span title={j.title} style={{ minWidth: 0, fontSize: 12, lineHeight: '17px', color: ok ? 'var(--text-2)' : 'var(--muted)', textDecoration: ok ? 'none' : 'line-through', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', cursor: 'default' }}>{j.title}</span>}
                      {j.reason && <Helper title={j.reason} style={{ minWidth: 0, color: ok ? 'var(--muted)' : 'var(--bad)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{j.reason}</Helper>}
                      {(j.matched_queries || []).length > 0 && <Helper title={j.matched_queries.join('\n')} style={{ minWidth: 0, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>found by {j.matched_queries.map((t) => `“${t}”`).join(', ')}</Helper>}
                      {/* A kept row the body scan couldn't run on isn't a promise — say which
                          check is missing rather than let the run silently mark it `ignored`. */}
                      {ok && needsDesc(j) && <Helper title="The preview had no posting text, so the body exclusion phrases were not checked; a run checks them" style={{ minWidth: 0, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>posting body text check was skipped</Helper>}
                    </span>
                    <Helper title={j.location} style={{ flex: '0 0 116px', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', paddingRight: 8 }}>{j.location}</Helper>
                    <span title={j.salary || ''} style={{ flex: '0 0 120px', textAlign: 'right', fontFamily: 'var(--numeral-face)', fontSize: 9.5, color: 'var(--text-2)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{j.salary || '—'}</span>
                    <span style={{ flex: '0 0 44px', textAlign: 'center', fontSize: 11, color: hasDesc ? 'var(--accent)' : 'var(--line-strong)' }}>{hasDesc ? '✓' : '✕'}</span>
                    <span style={{ flex: '0 0 66px', display: 'flex', justifyContent: 'flex-end' }}>
                      {/* A body-phrase drop is stored as `ignored`, not filtered out — label it as what it becomes. */}
                      {/* ui: keep — per-row verdict badge (Tag role), not a control */}
                      {/* A global-list drop reads GLOBAL, not a bare OUT — the row passed this search's own filters. */}
                      <span title={j.reason || 'Passed all filters'} style={{ fontSize: 9.5, letterSpacing: '.06em', textTransform: 'uppercase', padding: '2px 7px', borderRadius: 'var(--radius-control)', background: ok ? 'var(--accent-soft)' : j.body_excluded_by ? 'var(--warn-soft)' : 'var(--bad-soft)', color: ok ? 'var(--good)' : j.body_excluded_by ? 'var(--warn)' : 'var(--bad)', cursor: j.reason ? 'help' : 'default' }}>{ok ? 'Kept' : j.body_excluded_by ? 'Ignored' : globalOut(j) ? 'Global' : 'Out'}</span>
                    </span>
                  </div>
                )
              })}
              {rows.length === 0 && (
                <div style={{ padding: 32, textAlign: 'center', fontSize: 12.5, color: 'var(--muted)' }}>
                  {tab === 'filtered' ? 'Nothing was filtered out.' : tab === 'kept' ? 'Nothing passed the filters.' : 'No results returned.'}
                </div>
              )}
            </div>
            )}

            <FooterRow variant="compact" bg="page" style={{ flex: '0 0 auto', fontSize: 11.5, color: 'var(--text-2)' }}>
              {/* Three buckets, not two — a body-phrase drop is stored as `ignored` by
                  the run, distinct from "filtered". */}
              <span>
                <b style={{ color: 'var(--good)' }}>{nKept} kept</b> · <b style={{ color: 'var(--bad)' }}>{nTitleFiltered} title-filtered</b>
                {/* The global list gets its own term, like the Companies footer */}
                {nGlobalExcluded > 0 && (
                  <> · <b style={{ color: 'var(--bad)' }}>{nGlobalExcluded} removed by the global list</b>
                    {nPassSearch != null && <span style={{ color: 'var(--muted)' }}> ({nPassSearch} pass this search’s filters)</span>}
                  </>
                )}
                {nBodyExcluded > 0 && <> · <b style={{ color: 'var(--warn)' }}>{nBodyExcluded} would be ignored (body phrases)</b></>}
                {' · '}{nRaw} found{d.duration != null && <span style={{ color: 'var(--muted)' }}> · {d.duration}s</span>}
                {nBodyUnchecked > 0 && <span style={{ color: 'var(--muted)' }}> · {nBodyUnchecked} with the posting body text check skipped</span>}
              </span>
              <Pill onClick={onClose} style={{ marginLeft: 'auto' }}>Close</Pill>
            </FooterRow>
          </>
        )}
    </ModalPanel>
  )
}
