// Saved Feed views: a name for a set of filters, a sort order and a title search. Kept in this
// browser for the account that made them; an account switch clears them with the filters
// themselves, since they name that account's companies and searches (accounts.js).
import { FILTER_DEFAULTS, cleanFilters, sameFilters } from './feedFilters'

export const VIEWS_KEY = 'v2_feed_views'
export const MAX_VIEWS = 30
export const MAX_NAME = 60
const SORTS = ['score', 'date', 'salary', 'company']

const cleanView = (v) => (v && typeof v === 'object' && typeof v.name === 'string' && v.name.trim()
  ? { id: String(v.id || v.name), name: v.name.trim().slice(0, MAX_NAME), filters: cleanFilters(v.filters),
      sort: SORTS.includes(v.sort) ? v.sort : 'score', title: typeof v.title === 'string' ? v.title : '' }
  : null)

export function loadViews() {
  try {
    const list = JSON.parse(localStorage.getItem(VIEWS_KEY))
    return Array.isArray(list) ? list.map(cleanView).filter(Boolean).slice(0, MAX_VIEWS) : []
  } catch { return [] }
}
/** false when the browser did not keep it (storage blocked or full), so the screen can say so. */
export function storeViews(views) {
  try { localStorage.setItem(VIEWS_KEY, JSON.stringify(views)); return true } catch { return false }
}

const taken = (views, name, exceptId) => views.some((v) => v.id !== exceptId && v.name.toLowerCase() === name.toLowerCase())
/** Why a name cannot be used, or ''. */
export function nameProblem(views, raw, exceptId) {
  const name = (raw || '').trim()
  if (!name) return 'Type a name'
  if (name.length > MAX_NAME) return `Use ${MAX_NAME} characters or fewer`
  return taken(views, name, exceptId) ? 'A view with this name exists' : ''
}

const newId = () => `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 7)}`
export const addView = (views, name, state) => [...views, cleanView({ ...state, id: newId(), name })].slice(0, MAX_VIEWS)
export const renameView = (views, id, name) => views.map((v) => (v.id === id ? { ...v, name: name.trim() } : v))
export const deleteView = (views, id) => views.filter((v) => v.id !== id)

/** Whether the list on screen is exactly this view. */
export const isCurrent = (view, state) => sameFilters(view.filters, state.filters) && view.sort === state.sort && view.title === (state.title || '')

// Offered in the menu, never applied or stored on their own.
const example = (id, name, hint, filters, sort = 'score') => ({ id, name, hint, filters: { ...FILTER_DEFAULTS, ...filters }, sort, title: '' })
export const EXAMPLES = [
  example('ex-cleared', 'Cleared, high score', 'Mentions a clearance, score 70 or more', { clearance: ['any'], min_score: '70' }),
  example('ex-pay', 'High score, pay to confirm', 'Score 70 or more, pay not stated or only estimated', { min_score: '70', salary_state: ['estimated', 'unknown'] }),
  example('ex-week', 'New this week', 'Posted in the last 7 days, or no posting date', { posted_within: '7', posted_unknown: true }, 'date'),
  example('ex-stale', 'Scores to refresh', 'Out of date or failed', { status: ['new', 'saved'], score_state: ['stale', 'failed'] }),
]
