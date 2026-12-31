// When an application's next action is due, in words. A date without a time is the user's own
// day, so everything here compares calendar days in the browser's zone, never instants.
const DAY = 86400000
const pad = (n) => String(n).padStart(2, '0')
export const isoDay = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`

// '2027-02-01' (or a timestamp) as local midnight; null when it is not a date.
export const dayOf = (value) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(value || '')
  return m ? new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])) : null
}
// Whole days from today: negative = past. Rounded, because a clock change makes a day 23 or 25 hours.
export const daysUntil = (value, now = new Date()) => {
  const day = dayOf(value)
  return day ? Math.round((day - new Date(now.getFullYear(), now.getMonth(), now.getDate())) / DAY) : null
}
export const dayText = (value, now = new Date()) => {
  const day = dayOf(value)
  if (!day) return ''
  return day.toLocaleDateString(undefined, { day: 'numeric', month: 'short', ...(day.getFullYear() === now.getFullYear() ? {} : { year: 'numeric' }) })
}

// A closed application waits for nothing.
const open = (a) => ['applied', 'interview', 'offer'].includes(a.status)
export const isOverdue = (a, now) => open(a) && !!a.next_action_date && daysUntil(a.next_action_date, now) < 0

// The mark on a row: { text, ink, late }, or null without a date.
export function dueOf(a, now) {
  if (!a.next_action_date || !open(a)) return null
  const n = daysUntil(a.next_action_date, now)
  if (n === null) return null
  if (n < 0) return { text: `Overdue ${-n} day${n === -1 ? '' : 's'}`, ink: 'var(--bad)', late: true }
  if (n < 2) return { text: n ? 'Due tomorrow' : 'Due today', ink: 'var(--warn)', late: false }
  return { text: `Due ${dayText(a.next_action_date, now)}`, ink: 'var(--muted)', late: false }
}

export const DUE_FILTERS = [['overdue', 'Overdue'], ['week', 'Due in 7 days'], ['none', 'No next action']]
export const dueFilter = (id, now) => (a) => {
  if (id === 'overdue') return isOverdue(a, now)
  if (id === 'none') return open(a) && !a.next_action && !a.next_action_date
  const n = daysUntil(a.next_action_date, now)
  return open(a) && n !== null && n >= 0 && n <= 7
}
