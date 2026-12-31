// What the Searches screen needs for a USAJOBS search: its extra filters (search.source_options,
// checked by backend/scraper/source_options.py) as form fields, payload and one-line summary.
import React from 'react'
import { Helper, Label, Pill } from '../ui'

export const HIRING_PATHS = [['public', 'The public'], ['vet', 'Veterans'], ['nguard', 'National Guard and reserves'],
  ['disability', 'Individuals with a disability'], ['native', 'Native Americans']]
// Codes 1, 2 and 6 are in the numbering, but their names were not in the parts of the USAJOBS
// documentation that could be read, so they stay numbers instead of a guess.
export const CLEARANCES = [['0', 'Not required'], ['1', 'Code 1'], ['2', 'Code 2'], ['3', 'Top Secret'],
  ['4', 'Sensitive Compartmented Information'], ['5', 'Q access'], ['6', 'Code 6'], ['7', 'L access'], ['8', 'Other']]
const DAYS = [1, 60]

const labels = (list, keys) => list.filter(([k]) => (keys || []).includes(k)).map(([, l]) => l)
const text = (v) => (v == null ? '' : String(v))
const codes = (v) => text(v).split(/[\s,;]+/).filter(Boolean)
const number = (v) => { const n = parseInt(text(v).replace(/,/g, ''), 10); return n > 0 ? n : null }

export const usajobsDraft = (o) => ({
  series: (o?.series || []).join(', '), agencies: (o?.agencies || []).join(', '),
  hiring_paths: [...(o?.hiring_paths || [])], clearances: [...(o?.clearances || [])],
  pay_min: text(o?.pay_min), pay_max: text(o?.pay_max), posted_within_days: text(o?.posted_within_days),
})

export const usajobsPayload = (d) => {
  const days = number(d.posted_within_days)
  return {
    series: codes(d.series), agencies: codes(d.agencies), hiring_paths: d.hiring_paths, clearances: d.clearances,
    pay_min: number(d.pay_min), pay_max: number(d.pay_max), posted_within_days: days && Math.min(DAYS[1], days),
  }
}

export const usajobsError = (s) => ((s.search_term || '').trim() || s.source_options?.series?.length || s.source_options?.agencies?.length
  ? null : 'Add a keyword, an occupational series or an agency before running')

// "series 2210 · Veterans · from $90,000 a year · last 7 days"
export const usajobsBits = (o) => {
  const usd = (n) => `$${Number(n).toLocaleString('en-US')}`
  const pay = o?.pay_min && o?.pay_max ? `${usd(o.pay_min)}–${usd(o.pay_max)} a year`
    : o?.pay_min ? `from ${usd(o.pay_min)} a year` : o?.pay_max ? `up to ${usd(o.pay_max)} a year` : null
  const clearances = labels(CLEARANCES, o?.clearances)
  return [
    o?.series?.length && `series ${o.series.join(', ')}`,
    o?.agencies?.length && `agency ${o.agencies.join(', ')}`,
    labels(HIRING_PATHS, o?.hiring_paths).join(', '),
    clearances.length && `clearance: ${clearances.join(', ')}`,
    pay,
    o?.posted_within_days && `last ${o.posted_within_days} day${o.posted_within_days === 1 ? '' : 's'}`,
  ].filter(Boolean)
}

export const USAJOBS_NOTE = 'Federal job announcements from the official USAJOBS search, asked with your own key from Settings › USAJOBS. '
  + 'A new search starts paused, and nothing is sent until a key is saved and you test or run it. This source has not been tried with a real key yet, so start with Test. '
  + 'Pay and grade are the range announced, not an offer, and the agency decides who qualifies.'

// `Cell` is the screen's own labelled field.
export function usajobsCells({ d, set, Cell, resultsWanted }) {
  const o = d.source_options
  const pick = (patch) => set({ source_options: { ...o, ...patch } })
  return [
    <Cell key="term" label="Keywords" mono value={d.search_term} onChange={(v) => set({ search_term: v })} placeholder="e.g. network engineer"
      sub="Announcements with all of these words or their synonyms" />,
    <Cell key="series" label="Occupational series" mono value={o.series} onChange={(v) => pick({ series: v })} placeholder="e.g. 2210"
      sub="Four digits: 2210 is information technology. Commas between several." />,
    <Cell key="loc" label="Location" value={d.location} onChange={(v) => set({ location: v })} placeholder="e.g. Denver, Colorado" sub="Empty = everywhere" />,
    <Cell key="agency" label="Agency codes" mono value={o.agencies} onChange={(v) => pick({ agencies: v })} placeholder="Any agency"
      sub="Codes from the USAJOBS agency list, not names" />,
    <Cell key="pmin" label="Lowest yearly pay · USD" mono type="number" min={0} value={o.pay_min} onChange={(v) => pick({ pay_min: v })} placeholder="Any" />,
    <Cell key="pmax" label="Highest yearly pay · USD" mono type="number" min={0} value={o.pay_max} onChange={(v) => pick({ pay_max: v })} placeholder="Any" />,
    <Cell key="days" label="Posted within · 1–60 days" mono type="number" min={DAYS[0]} max={DAYS[1]} value={o.posted_within_days}
      onChange={(v) => pick({ posted_within_days: v })} placeholder="Any time" />,
    resultsWanted,
  ]
}

function Choices({ label, list, picked, onPick, children }) {
  return (
    <div role="group" aria-label={label} style={{ display: 'flex', alignItems: 'center', gap: 7, flexWrap: 'wrap' }}>
      <Label style={{ marginRight: 3 }}>{label}</Label>
      {list.map(([id, name]) => {
        const on = picked.includes(id)
        return (
          <Pill key={id} size="sm" on={on} onClick={() => onPick(on ? picked.filter((x) => x !== id) : [...picked, id])}>
            <span aria-hidden="true">{on ? '✓' : '○'}</span>{name}
          </Pill>
        )
      })}
      <Helper size="xs" style={{ flexBasis: '100%' }}>{children}</Helper>
    </div>
  )
}

export function UsajobsChoices({ d, set }) {
  const o = d.source_options
  const pick = (patch) => set({ source_options: { ...o, ...patch } })
  return (
    <>
      <Choices label="Hiring paths" list={HIRING_PATHS} picked={o.hiring_paths} onPick={(v) => pick({ hiring_paths: v })}>
        Who the announcement is open to. None picked = no filter. Each job shows the paths its announcement names; other paths appear there by their code.
      </Choices>
      <Choices label="Security clearance" list={CLEARANCES} picked={o.clearances} onPick={(v) => pick({ clearances: v })}>
        What the announcement requires. None picked = no filter. The names of codes 1, 2 and 6 could not be confirmed: look them up in the USAJOBS clearance list first.
      </Choices>
      <Helper>
        Location, agency, pay and posted within could not be checked against the USAJOBS documentation. Run a Test and see that they narrow the list; a job whose own pay or date does not fit is also dropped here.
      </Helper>
    </>
  )
}
