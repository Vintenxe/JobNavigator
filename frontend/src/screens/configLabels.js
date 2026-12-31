// What a configuration file holds, in the words of the screens it comes from (ConfigPanel.jsx).
// One key per line: backend/tests/test_config_transfer.py checks that none is missing.
import { usajobsBits } from './usajobs'
import { describeCron } from '../time'
import { modeOf } from '../searchModes'

export const FIELD_LABELS = {
  search_mode: 'Type',
  search_terms: 'Search terms',
  search_term: 'Search term',
  sources: 'Boards',
  direct_url: 'Address',
  location: 'Location',
  country: 'Country',
  is_remote: 'Remote',
  job_types: 'Employment types',
  source_options: 'USAJOBS options',
  job_type: 'Employment type',
  hours_old: 'Posted within',
  results_wanted: 'Results per query',
  group_budget: 'New jobs per run, at most',
  run_interval_minutes: 'Runs',
  auto_scoring_depth: 'Scoring',
  title_include_keywords: 'Titles must contain',
  title_exclude_keywords: 'Titles must not contain',
  company_filter: 'Only these companies',
  company_exclude: 'Not these companies',
  exclude_active_companies: 'Skip companies scraped directly',
  require_salary: 'Only with a salary',
  max_pages: 'Pages, at most',
  min_fit_score: 'Lowest fit score',
  category: 'Category',
  priority: 'Priority',
}

// [group, {key: label}], in the order of the summary.
export const SETTING_GROUPS = [
  ['Filters', {
    title_exclude_global: 'Titles to skip',
    company_exclude_global: 'Companies to skip',
    body_exclusion_phrases: 'Phrases to skip',
    job_countries_allowed: 'Allowed countries',
    dedup_copy_link: 'Same posting, another link',
    dedup_copy_city: 'Same role, another city',
    dedup_copy_repost: 'Same role, new posting',
    dedup_distinct_requisitions: 'Same text, another job number',
    dedup_tracking_params: 'Address parts ignored when comparing',
  }],
  ['Scoring and writing', {
    scoring_default_depth: 'Scoring depth',
    scoring_full_scope: 'Full run over several résumés',
    scoring_candidate_context: 'Send facts from the Persona with a score',
    scoring_job_text_chars: 'Characters of a posting to send',
    scoring_max_jobs_per_pass: 'Most jobs per automatic scoring pass',
    on_save_action: 'Score a job when it is saved',
    tailor_auto_quick_score: 'Score after tailoring',
    fit_score_threshold: 'Alert from score',
    prompt_caching_enabled: 'Prompt caching',
    resume_template: 'Résumé template',
    cover_letter_template: 'Letter template',
    cover_letter_default_voice: 'Letter voice',
    autofill_default_length: 'Form answer length, characters',
    prep_include: 'Interview prep includes',
    email_llm_enabled: 'Sort email replies with AI',
    email_llm_confidence_threshold: 'Email sorting, lowest confidence',
  }],
  ['Schedule and limits', {
    scrape_interval_minutes: 'Company and search runs',
    email_check_interval_minutes: 'Email check',
    digest_cron: 'Telegram digest',
    reject_cron: 'Auto-reject',
    auto_reject_after_days: 'Auto-reject after days without a reply',
    cleanup_cron: 'Job cleanup',
    job_archive_after_days: 'Remove skipped jobs after days',
    h1b_cron: 'H-1B refresh',
    backup_cron: 'Database backup',
    scrape_max_concurrent: 'Scrapes at once',
    scoring_max_concurrent: 'Scores at once',
    tailoring_max_concurrent: 'Tailoring runs at once',
  }],
  ['Prompts', {
    scoring_rubric: 'Scoring rubric',
    scoring_output_light: 'Light score format',
    scoring_output_full: 'Full score format',
    cv_tailor_prompt: 'Résumé tailoring prompt',
    persona_tailor_prompt: 'Persona tailoring prompt',
    cover_letter_prompt: 'Cover letter prompt',
    cover_letter_voice_presets: 'Letter voices',
    autofill_prompt: 'Autofill prompt',
    prep_ask: 'Interview prep questions',
    email_llm_prompt: 'Email sorting prompt',
  }],
]
const SETTING_LABELS = Object.assign({}, ...SETTING_GROUPS.map(([, keys]) => keys))
export const settingLabel = (key) => SETTING_LABELS[key] || key
export const fieldLabel = (key) => FIELD_LABELS[key] || key

const WORDS = {
  off: 'Off', light: 'Light', full: 'Full', best: 'One report, for the best résumé', each: 'A report for each résumé',
  ignored: 'Hide', new: 'Keep in the feed', follow: 'Treat like the other copies',
  same_as_resume: 'Same as the résumé', last_selected: 'Last selected',
  zip_recruiter: 'ZipRecruiter', linkedin: 'LinkedIn', bdjobs: 'BDJobs',
  fulltime: 'Full-time', contract: 'Contract', parttime: 'Part-time', internship: 'Internship',
}
const EVERY = ['scrape_interval_minutes', 'email_check_interval_minutes']
const NAMED = ['job_type', 'job_types', 'sources']
const word = (x) => WORDS[x] || String(x).replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase())
export const NOT_SET = 'Not set'

const minutes = (n) => {
  const [size, unit] = n % 1440 === 0 ? [n / 1440, 'day'] : n % 60 === 0 ? [n / 60, 'hour'] : [n, 'minute']
  return size === 1 ? `Every ${unit}` : `Every ${size} ${unit}s`
}
const age = (h) => (h % 24 === 0 ? `${h / 24} day${h === 24 ? '' : 's'}` : `${h} hours`)

// One value of a file or of this install, as a person reads it.
export function shownValue(key, v) {
  if (key.endsWith('_cron')) return v ? `${describeCron(String(v))?.text || v} UTC` : 'Off'
  if (EVERY.includes(key)) return Number(v) > 0 ? minutes(Number(v)) : 'Off'
  if (key === 'auto_reject_after_days' && Number(v) === 0) return 'Off'
  if (key === 'run_interval_minutes') return Number(v) > 0 ? minutes(Number(v)) : 'With every scheduled run'
  if (key === 'is_remote') return v === true ? 'Remote only' : v === false ? 'Not remote' : 'Any'
  if (v === null || v === undefined || v === '' || (Array.isArray(v) && !v.length)) return NOT_SET
  if (key === 'search_mode') return modeOf(v)?.label || String(v)
  if (key === 'country') return String(v).length <= 3 ? String(v).toUpperCase() : word(v)
  if (key === 'hours_old') return age(Number(v))
  if (key === 'source_options') return usajobsBits(v).join(' · ') || NOT_SET
  if (key === 'search_terms' && Array.isArray(v)) return v.map((t) => `${t?.term ?? t}${t?.enabled === false ? ' (off)' : ''}`).join(' · ')
  if (key === 'cover_letter_voice_presets' && Array.isArray(v)) return v.map((p) => p?.label || p?.id).join(' · ')
  if (Array.isArray(v)) return v.map((x) => (NAMED.includes(key) ? word(x) : x)).join(' · ')
  if (v === true || v === 'true') return 'On'
  if (v === false || v === 'false') return 'Off'
  return WORDS[v] || String(v)
}

// The rows of one search: what is set, not every default. `search_terms` and `job_types` win over
// the single fields, which repeat their first entry.
const QUIET = { min_fit_score: 0, exclude_active_companies: false, require_salary: false, group_budget: null, priority: null }
export function searchRows(s) {
  return Object.keys(FIELD_LABELS)
    .filter((k) => k in s && !(k in QUIET && (s[k] ?? QUIET[k]) === QUIET[k]))
    .filter((k) => !(k === 'max_pages' && (s.search_mode || 'keyword') === 'keyword'))     // boards are not paged there
    .filter((k) => !(k === 'search_term' && s.search_terms?.length) && !(k === 'job_type' && s.job_types?.length))
    .map((k) => [fieldLabel(k), shownValue(k, s[k])])
    .filter(([, text]) => text !== NOT_SET)
}

// The settings of a file as [group title, [[label, value]]], empty groups left out.
export function settingRows(settings) {
  const by = new Map((settings || []).map((s) => [s.key, s.value]))
  return SETTING_GROUPS
    .map(([title, keys]) => [title, Object.entries(keys).filter(([k]) => by.has(k)).map(([k, label]) => [label, shownValue(k, by.get(k))])])
    .filter(([, rows]) => rows.length)
}
