// How a run or a Test of a search with several terms went: the totals in one line, what the
// boards could not do, and one row per term, job type and board. Shown in the open editor
// (last run) and in the Test window. `b` is the served query_breakdown.
import React from 'react'
import { Helper, Label, Mono, Tag } from '../ui'
import { jobTypeLabel } from '../searchTerms'
import { whenShort } from '../time'

const BOARDS = { linkedin: 'LinkedIn', indeed: 'Indeed', zip_recruiter: 'ZipRecruiter', google: 'Google Jobs', glassdoor: 'Glassdoor', bayt: 'Bayt', naukri: 'Naukri', bdjobs: 'BDJobs' }
const boardName = (k) => BOARDS[k] || k

// status -> [what the row says, tone]. "No results" is an answer; "Failed" is not.
const STATUS = {
  ok: ['Found', 'good'], empty: ['No results', 'neutral'], failed: ['Failed', 'bad'],
  cooldown: ['Waiting', 'warn'], skipped: ['Not asked', 'neutral'],
}

// [text, tone] pieces of the totals, zeroes left out except fetched and new
export function totalsOf(b, preview) {
  const t = b?.totals || {}
  const count = (s) => (b?.queries || []).filter((q) => q.status === s).length
  const out = [[`${t.fetched || 0} fetched${t.requested ? ` of ${t.requested} asked for` : ''}`]]
  if (t.duplicate) out.push([`${t.duplicate} repeat${t.duplicate === 1 ? '' : 's'}`])
  out.push([`${t.unique || 0} different`], [preview ? `${t.new || 0} would be new` : `${t.new || 0} new`, t.new ? 'good' : undefined])
  if (t.known) out.push([`${t.known} already in your feed`])
  if (t.filtered) out.push([`${t.filtered} filtered out`])
  if (t.over_budget) out.push([preview ? `${t.over_budget} over the limit of new jobs` : `${t.over_budget} left for the next run`, 'warn'])
  const failed = count('failed'); const waiting = count('cooldown'); const skipped = count('skipped')
  if (failed) out.push([`${failed} request${failed === 1 ? '' : 's'} failed`, 'bad'])
  if (waiting) out.push([`${waiting} not sent, board waiting`, 'warn'])
  if (skipped) out.push([`${skipped} not sent, run ended first`, 'warn'])
  return out
}
export const hasTrouble = (b) => (b?.queries || []).some((q) => q.status !== 'ok' && q.status !== 'empty') || !!b?.totals?.over_budget

export function TotalsLine({ b, preview, style }) {
  return (
    <span style={{ fontSize: 11.5, lineHeight: '17px', color: 'var(--text-2)', ...style }}>
      {totalsOf(b, preview).map(([text, tone], i) => (
        <React.Fragment key={text}>{i > 0 && ' · '}<span style={tone ? { color: `var(--${tone})` } : undefined}>{text}</span></React.Fragment>
      ))}
    </span>
  )
}

export function QueryNotes({ notes }) {
  return (notes || []).map((n) => <Helper key={n}>{n.replace(/\.?$/, '.')}</Helper>)
}

// "HTTP 429" or a bare "429" -> what it means
const CODES = { 429: 'too many requests', 403: 'access refused' }
export const refusalText = (text) => {
  const code = /^(?:HTTP )?(429|403)$/.exec(text || '')?.[1]
  return code ? `${CODES[code]} (HTTP ${code})` : text
}
// The texts of a board that was left alone rather than tried (jobspy.py `_ask`).
export const notAsked = (text) => /^(waiting until|not asked again)/.test(text || '')
// The backend writes a board's waiting time in UTC; the screen shows the reader's own.
export const localTimes = (text) => String(text).replace(/(\d{4}-\d\d-\d\d) (\d\d:\d\d) UTC/g, (_, d, t) => whenShort(new Date(`${d}T${t}Z`)))

const cell = { padding: '6px 10px', textAlign: 'left', verticalAlign: 'top', borderBottom: '1px solid var(--line-soft)' }
const num = { ...cell, textAlign: 'right', whiteSpace: 'nowrap' }

export function QueryTable({ b, preview, maxHeight = 260, style }) {
  // One block per term, in the order the terms are asked in; the served rows go job type by job type.
  const byTerm = new Map()
  for (const q of b?.queries || []) byTerm.set(q.term, [...(byTerm.get(q.term) || []), q])
  const typed = (b?.queries || []).some((q) => q.job_type)
  const head = (text, right) => <th scope="col" style={{ ...(right ? num : cell), position: 'sticky', top: 0, zIndex: 1, background: 'var(--head-bg-page)' }}><Label>{text}</Label></th>
  return (
    // The scrolling box is a tab stop, so that the keyboard can scroll it.
    <div className="v2-scroll" tabIndex={0} role="region" aria-label="Results by term" style={{ maxHeight, overflow: 'auto', ...style }}>
      <table style={{ width: '100%', borderCollapse: 'separate', borderSpacing: 0, fontSize: 11.5, lineHeight: '17px' }}>
        <thead>
          <tr>{head('Term')}{typed && head('Job type')}{head('Board')}{head('Result')}{head('Fetched', true)}{head(preview ? 'Would be new' : 'New', true)}</tr>
        </thead>
        <tbody>
          {[...byTerm].map(([term, rows]) => rows.map((q, i) => {
            const [label, tone] = STATUS[q.status] || [q.status, 'neutral']
            return (
              <tr key={`${term}|${q.job_type}|${q.source}`}>
                {i === 0 && <th scope="row" rowSpan={rows.length} style={{ ...cell, fontWeight: 400, maxWidth: 260, overflowWrap: 'anywhere' }}><Mono size="lg" code>{term || 'No term'}</Mono></th>}
                {typed && <td style={cell}>{q.job_type ? jobTypeLabel(q.job_type) : 'Not filtered'}</td>}
                <td style={cell}>{boardName(q.source)}</td>
                <td style={cell}>
                  <Tag tone={tone}>{label}</Tag>
                  {q.error && <Helper style={{ marginLeft: 7 }}>{refusalText(localTimes(q.error))}</Helper>}
                </td>
                <td style={num}>{q.fetched}</td>
                <td style={num}>{q.new}</td>
              </tr>
            )
          }))}
        </tbody>
      </table>
    </div>
  )
}
