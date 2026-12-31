// What the user wants scoring to know besides the résumé: the Persona's `scoring_profile` node.
// Every field is optional, and an empty one is stored as nothing at all: "not said" is an answer of
// its own, never "no". The values and limits are the server's (backend/analyzer/scoring_context.py).
import React, { useMemo, useRef } from 'react'
import { Check, DashedAdd, Helper, Input, Label, Notice, RemoveX, Select, Textarea } from '../ui'

export const LEVELS = [['none', 'None held'], ['public_trust', 'Public Trust'], ['confidential', 'Confidential'],
  ['secret', 'Secret'], ['top_secret', 'Top Secret'], ['ts_sci', 'TS/SCI'], ['other', 'Another one']]
export const STATUSES = [['active', 'Active, in use now'], ['current', 'Current, not in use'], ['expired', 'Expired'],
  ['eligible', 'Eligible, not held'], ['unknown', 'Not sure']]
export const CERT_STATUSES = [['earned', 'Earned'], ['in_progress', 'In progress'], ['planned', 'Planned']]
const TYPES = [['fulltime', 'Full-time'], ['parttime', 'Part-time'], ['contract', 'Contract'], ['internship', 'Internship'],
  ['temporary', 'Temporary'], ['perdiem', 'Per diem']]
const WAYS = [['remote', 'Remote'], ['hybrid', 'Hybrid'], ['onsite', 'On-site']]
const MOVES = [['nationwide', 'Yes, anywhere in the country'], ['listed', 'Yes, but only to places I list'], ['no', 'No']]
const PERIODS = [['year', 'a year'], ['hour', 'an hour']]
const BENEFITS = [['yes', 'Required'], ['no', 'Not required']]

// Placeholders show a format, never a value that could be taken for an answer already given.
const empty = (v) => v === undefined || v === null || (typeof v === 'string' && !v.trim()) || (Array.isArray(v) && v.length === 0)
const list = (v) => (Array.isArray(v) ? v : [])
const FIELDS = ['clearance.level', 'clearance.status', 'clearance.detail', 'clearance.confirmed_on', 'certifications', 'employment_types',
  'work_arrangements', 'relocation', 'relocation_places', 'min_compensation', 'benefits_required', 'benefits_notes', 'availability', 'objectives']
const read = (profile, path) => path.split('.').reduce((o, k) => (o == null ? undefined : o[k]), profile)
export const scoringCount = (profile) => ({ set: FIELDS.filter((f) => !empty(read(profile, f))).length, of: FIELDS.length })

const complete = (c) => !empty(c?.name) && !empty(c?.status)
// What is sent: blank fields left out, and a certification only once it has a name and a status.
export function scoringPayload(profile) {
  const out = {}
  for (const [k, v] of Object.entries(profile || {})) if (!empty(v)) out[k] = v
  if (out.clearance) {
    out.clearance = Object.fromEntries(Object.entries(out.clearance).filter(([, v]) => !empty(v)))
    if (!Object.keys(out.clearance).length) delete out.clearance
  }
  if (out.certifications) {
    out.certifications = out.certifications.filter(complete)
    if (!out.certifications.length) delete out.certifications
  }
  if (out.relocation_places) {
    out.relocation_places = out.relocation_places.map((p) => p.trim()).filter(Boolean)
    if (!out.relocation_places.length) delete out.relocation_places
  }
  return out
}
// "scoring_profile.clearance.level: must be …; scoring_profile.min_compensation: …" → { field: message }.
// A certification's index counts the rows that were sent; it is put back to the row on the screen.
export function scoringErrors(detail, profile) {
  const out = {}
  const rows = list(profile?.certifications).map((c, i) => (complete(c) ? i : -1)).filter((i) => i >= 0)
  for (const part of String(detail || '').split(/;\s*(?=scoring_profile\b)/)) {
    const m = /^scoring_profile\.?([^:]*):\s*(.+)$/s.exec(part.trim())
    if (!m) continue
    const field = m[1].replace(/^certifications\[(\d+)\]/, (_, n) => `certifications[${rows[n] ?? n}]`)
    out[field] = `${m[2][0].toUpperCase()}${m[2].slice(1)}.`
  }
  return out
}

const NOT_SAID = '__not_said__'
// A choice whose first option is "Not said": that is where it starts, and it can be put back.
function Choice({ value, options, onChange, ariaLabel, invalid }) {
  const all = useMemo(() => [[NOT_SAID, 'Not said'], ...options], [options])
  return <Select value={empty(value) ? NOT_SAID : value} options={all} ariaLabel={ariaLabel} invalid={invalid}
    onPick={(v) => onChange(v === NOT_SAID ? undefined : v)} style={{ flex: '0 0 auto', width: '100%' }} />
}
const Cell = ({ label, error, help, wide, children }) => (
  <div style={{ display: 'flex', flexDirection: 'column', gap: 4, minWidth: 0, gridColumn: wide ? 'span 2' : 'auto' }}>
    <Label>{label}</Label>
    {children}
    <Problem text={error} />
    {help && <Helper size="xs" style={{ textWrap: 'pretty' }}>{help}</Helper>}
  </div>
)
const Problem = ({ text }) => (text ? <Helper size="xs" style={{ color: 'var(--bad)' }}><span role="alert">{text}</span></Helper> : null)
const Part = ({ title, children }) => (
  <div role="group" aria-label={title} style={{ display: 'flex', flexDirection: 'column', gap: 8, paddingTop: 12, borderTop: '1px solid var(--line-soft)' }}>
    <span style={{ fontSize: 12.5, lineHeight: '18px', fontWeight: 600 }}>{title}</span>
    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 9 }}>{children}</div>
  </div>
)
function Ticks({ options, value, onChange, label }) {
  const on = list(value)
  return (
    <div role="group" aria-label={label} style={{ display: 'flex', flexWrap: 'wrap', gap: '7px 14px' }}>
      {options.map(([v, l]) => <Check key={v} label={l} checked={on.includes(v)} onChange={(yes) => onChange(yes ? [...on, v] : on.filter((x) => x !== v))} />)}
    </div>
  )
}

// `profile` is the node as the user is editing it, half-filled rows included. `errors` are the
// server's, by field. `off` means scoring is set not to use any of this.
export default function ScoringProfile({ profile, errors = {}, off, onChange, onRemoved }) {
  const p = profile || {}
  const live = useRef(null)   // for an undo pressed after further edits
  live.current = (fn) => onChange({ ...p, certifications: fn(list(p.certifications)) }, 'certifications')
  const set = (key, value) => onChange({ ...p, [key]: value }, key)
  const clearance = p.clearance || {}
  const setClearance = (key, value) => onChange({ ...p, clearance: { ...clearance, [key]: value } }, `clearance.${key}`)
  const certs = list(p.certifications)
  const setCert = (i, key, value) => onChange({ ...p, certifications: certs.map((c, j) => (j === i ? { ...c, [key]: value } : c)) }, `certifications[${i}].${key}`)
  const listed = Object.keys(errors).length
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12, padding: '12px 14px 14px', borderTop: '1px solid var(--line-soft)' }}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
        <Helper style={{ textWrap: 'pretty' }}>
          When a job is scored, what you fill in here goes to your AI provider together with your résumé. Clearance is sent only when the
          posting asks about it, and so are your work authorization answers below. Relocation, remote work, notice period and start date from the screening defaults are sent too.
        </Helper>
        <Helper style={{ textWrap: 'pretty' }}>
          Your contact details, demographics and saved answers are never sent for scoring. Nothing here is filled in for you: “Not said” is not read as “no”.
        </Helper>
      </div>
      {off && <Notice tone="quiet" glyph="–"><Helper>Scoring is set not to use this profile. You can change that in Settings, under scoring.</Helper></Notice>}
      {listed > 0 && <Notice tone="bad" glyph="!"><Helper><span role="alert">Not saved. Fix the {listed === 1 ? 'marked field' : `${listed} marked fields`}, and it saves again.</span></Helper></Notice>}

      <Part title="Security clearance">
        <Cell label="Level" error={errors['clearance.level']}>
          <Choice value={clearance.level} options={LEVELS} ariaLabel="Clearance level" invalid={!!errors['clearance.level']} onChange={(v) => setClearance('level', v)} />
        </Cell>
        <Cell label="Status" error={errors['clearance.status']}>
          <Choice value={clearance.status} options={STATUSES} ariaLabel="Clearance status" invalid={!!errors['clearance.status']} onChange={(v) => setClearance('status', v)} />
        </Cell>
        <Cell label="Detail" error={errors['clearance.detail']}>
          <Input value={clearance.detail} maxLength={300} ariaLabel="Clearance detail" invalid={!!errors['clearance.detail']} onChange={(v) => setClearance('detail', v)} />
        </Cell>
        <Cell label="Last confirmed on" error={errors['clearance.confirmed_on']}>
          <Input value={clearance.confirmed_on} placeholder="YYYY-MM-DD" ariaLabel="Clearance last confirmed on" invalid={!!errors['clearance.confirmed_on']} onChange={(v) => setClearance('confirmed_on', v)} />
        </Cell>
      </Part>

      <Part title="Certifications">
        <div style={{ gridColumn: 'span 2', display: 'flex', flexDirection: 'column', gap: 9 }}>
          <Helper size="xs">Only an earned one counts as held. One in progress or planned is sent as not earned.</Helper>
          {certs.map((c, i) => {
            const err = (k) => errors[`certifications[${i}].${k}`]
            const name = c.name || `certification ${i + 1}`
            return (
              <div key={i} style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 7 }}>
                  <Input value={c.name} maxLength={120} placeholder="Name" ariaLabel={`Name of certification ${i + 1}`} invalid={!!err('name')} onChange={(v) => setCert(i, 'name', v)} style={{ flex: '2 1 130px', width: 'auto' }} />
                  <Select value={c.status || ''} options={CERT_STATUSES} placeholder="Earned?" ariaLabel={`Status of ${name}`} invalid={!!err('status')} onPick={(v) => setCert(i, 'status', v)} style={{ flex: '1 1 104px' }} />
                  <Input value={c.date} placeholder="YYYY-MM" ariaLabel={`Date of ${name}`} invalid={!!err('date')} onChange={(v) => setCert(i, 'date', v)} style={{ flex: '0 1 90px', width: 'auto' }} />
                  <RemoveX title={`Remove ${name}`} onClick={() => {
                    live.current((all) => all.filter((_, j) => j !== i))
                    onRemoved?.('Removed certification', () => live.current((all) => [...all.slice(0, i), c, ...all.slice(i)]))
                  }} />
                </div>
                {['name', 'status', 'date'].map((k) => <Problem key={k} text={err(k)} />)}
                {!complete(c) && <Helper size="xs">{empty(c.name) ? 'Give it a name and a status. It is saved once it has both.' : 'Choose earned, in progress or planned. It is saved once you do.'}</Helper>}
              </div>
            )
          })}
          <Problem text={errors.certifications} />
          <DashedAdd onClick={() => onChange({ ...p, certifications: [...certs, { name: '', date: '' }] }, 'certifications')}>+ Add certification</DashedAdd>
        </div>
      </Part>

      <Part title="The work you want">
        <Cell label="Employment types" wide error={errors.employment_types} help="None ticked means you have not said.">
          <Ticks label="Employment types" options={TYPES} value={p.employment_types} onChange={(v) => set('employment_types', v)} />
        </Cell>
        <Cell label="Where you work" wide error={errors.work_arrangements}>
          <Ticks label="Where you work" options={WAYS} value={p.work_arrangements} onChange={(v) => set('work_arrangements', v)} />
        </Cell>
        <Cell label="Would you relocate?" wide error={errors.relocation}>
          <Choice value={p.relocation} options={MOVES} ariaLabel="Would you relocate?" invalid={!!errors.relocation} onChange={(v) => set('relocation', v)} />
        </Cell>
        {(p.relocation === 'listed' || list(p.relocation_places).length > 0) && (
          <Cell label="Places, one per line" wide error={Object.entries(errors).find(([k]) => k.startsWith('relocation_places'))?.[1]}
            help={p.relocation === 'listed' ? undefined : 'Used only with “Yes, but only to places I list”.'}>
            <Textarea rows={2} value={list(p.relocation_places).join('\n')} ariaLabel="Places you would relocate to, one per line" placeholder="City, State"
              onChange={(v) => set('relocation_places', v ? v.split('\n') : [])} />
          </Cell>
        )}
      </Part>

      <Part title="Pay and benefits">
        <Cell label="Lowest pay you accept" wide error={errors.min_compensation || errors.compensation_currency || errors.compensation_period}
          help="A posting that gives no pay is marked unknown, not too low.">
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 7 }}>
            <Input value={p.min_compensation} inputMode="decimal" placeholder="Amount" ariaLabel="Lowest pay you accept" invalid={!!errors.min_compensation} onChange={(v) => set('min_compensation', v)} style={{ flex: '1 1 100px', width: 'auto' }} />
            <Input value={p.compensation_currency} maxLength={3} placeholder="e.g. USD" ariaLabel="Currency, three letters" invalid={!!errors.compensation_currency} onChange={(v) => set('compensation_currency', v)} style={{ flex: '0 0 84px', width: 84 }} />
            <Choice value={p.compensation_period} options={PERIODS} ariaLabel="Pay period" invalid={!!errors.compensation_period} onChange={(v) => set('compensation_period', v)} />
          </div>
        </Cell>
        <Cell label="Hours in a year" error={errors.hourly_annualization_hours} help="Turns hourly pay into yearly pay. Empty means 2,080.">
          <Input value={p.hourly_annualization_hours} inputMode="decimal" ariaLabel="Hours in a year" invalid={!!errors.hourly_annualization_hours} onChange={(v) => set('hourly_annualization_hours', v)} />
        </Cell>
        <Cell label="Benefits" error={errors.benefits_required}>
          <Choice value={p.benefits_required === true ? 'yes' : p.benefits_required === false ? 'no' : undefined} options={BENEFITS} ariaLabel="Benefits"
            onChange={(v) => set('benefits_required', v === undefined ? undefined : v === 'yes')} />
        </Cell>
        <Cell label="Which benefits matter" wide error={errors.benefits_notes}>
          <Input value={p.benefits_notes} maxLength={500} placeholder="For example health insurance" ariaLabel="Which benefits matter" invalid={!!errors.benefits_notes} onChange={(v) => set('benefits_notes', v)} />
        </Cell>
      </Part>

      <Part title="Availability and goals">
        <Cell label="When you can start" wide error={errors.availability}>
          <Input value={p.availability} maxLength={200} ariaLabel="When you can start" invalid={!!errors.availability} onChange={(v) => set('availability', v)} />
        </Cell>
        <Cell label="What you are looking for" wide error={errors.objectives}>
          <Textarea rows={3} value={p.objectives} maxLength={1000} ariaLabel="What you are looking for" invalid={!!errors.objectives} onChange={(v) => set('objectives', v)} />
        </Cell>
      </Part>
    </div>
  )
}
