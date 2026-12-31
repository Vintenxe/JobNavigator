// The parts of an application's detail pane that say what to do next and what was sent: the next
// action with its date, the preparation checklist, and the kept résumé and letter.
import React, { useEffect, useRef, useState } from 'react'
import api from '../api'
import { downloadErrorReason, saveBlob } from '../download'
import { Button, Card, Check, Helper, Input, Label, Link, RemoveX, Select } from '../ui'
import { daysUntil, dayText, dueOf } from './applicationDue'
import '../theme.css'

const SAVE_AFTER = 900
const COLUMN = { display: 'flex', flexDirection: 'column', gap: 6 }

// Saves on blur or Enter, and a moment after the last change. A date is sent only when it is
// complete: while a year is typed the browser reports years like 0002, and an unfinished date as ''.
// `save` answers false when it failed: the text stays, and goes again on the next blur or edit.
function useAutosave(stored, save, usable = () => true) {
  const [value, setValue] = useState(stored)
  const live = useRef(value), sent = useRef(stored), timer = useRef(null)
  const waiting = useRef(0)                      // saves of this field without an answer yet
  const saver = useRef(save); saver.current = save
  const flush = () => {
    clearTimeout(timer.current)
    const next = live.current.trim()
    if (next === sent.current || !usable(next)) return
    const was = sent.current
    sent.current = next
    waiting.current += 1
    Promise.resolve(saver.current(next)).then((ok) => {
      waiting.current -= 1
      if (ok === false && sent.current === next) sent.current = was
    })
  }
  const last = useRef(flush); last.current = flush
  useEffect(() => () => last.current(), [])      // another row opened within the wait
  // The server's value (an undo, a trimmed text) replaces the box unless the user is ahead of it.
  // Until this field's own save is answered, a row that another save brings back can be the older one.
  useEffect(() => {
    if (stored === sent.current || waiting.current) return
    if (live.current.trim() === sent.current) { live.current = stored; setValue(stored) }
    sent.current = stored
  }, [stored])
  const change = (v) => { live.current = v; setValue(v); clearTimeout(timer.current); timer.current = setTimeout(flush, SAVE_AFTER) }
  // A value that is saved by someone else, together with other fields.
  const put = (v) => { clearTimeout(timer.current); live.current = v; sent.current = v; setValue(v) }
  return { value, change, flush, put }
}
const wholeDate = (v) => v === '' || (/^\d{4}-\d{2}-\d{2}$/.test(v) && Number(v.slice(0, 4)) >= 2000)

export function NextStep({ app, onPatch, pushToast }) {
  const box = useRef(null)
  const action = useAutosave(app.next_action || '', (v) => onPatch({ next_action: v || null }))
  const badInput = () => !!box.current?.querySelector('input[type="date"]')?.validity?.badInput
  const date = useAutosave(app.next_action_date || '', (v) => onPatch({ next_action_date: v || null }), (v) => wholeDate(v) && !(v === '' && badInput()))
  const mark = dueOf(app)
  const left = daysUntil(app.closes_at)
  const patchBoth = (both) => { action.put(both.next_action || ''); date.put(both.next_action_date || ''); onPatch(both) }
  const done = () => {
    const was = { next_action: app.next_action || null, next_action_date: app.next_action_date || null }
    patchBoth({ next_action: null, next_action_date: null })
    pushToast({ kind: 'undo', msg: 'Next action done.', action: 'Undo', onAction: () => patchBoth(was) })
  }
  return (
    <section aria-label="Next action" style={COLUMN}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <Label>Next action · autosaves</Label>
        {(app.next_action || app.next_action_date) && <Link onClick={done} style={{ marginLeft: 'auto' }}>Mark done</Link>}
      </div>
      <div ref={box} style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
        <Input value={action.value} onChange={action.change} onBlur={action.flush} onKeyDown={(e) => { if (e.key === 'Enter') action.flush() }}
          maxLength={300} placeholder="e.g. Write to the recruiter" ariaLabel="Next action" style={{ flex: '1 1 190px', minWidth: 0 }} />
        <Input type="date" value={date.value} onChange={date.change} onBlur={date.flush} onKeyDown={(e) => { if (e.key === 'Enter') date.flush() }}
          ariaLabel="Due date of the next action" style={{ flex: '0 1 150px', minWidth: 0 }} />
      </div>
      <span role="status" style={{ display: 'flex', flexWrap: 'wrap', gap: '2px 12px' }}>
        {mark && <Helper style={{ color: mark.ink, fontWeight: mark.late ? 600 : 400 }}>{mark.text}</Helper>}
        {app.closes_at && <Helper>{left < 0 ? 'The posting closed on' : 'The posting closes on'} {dayText(app.closes_at)}{left === 0 ? ' (today)' : ''}</Helper>}
      </span>
    </section>
  )
}

export function Preparation({ app, onPatch }) {
  const steps = app.checklist || []
  const [text, setText] = useState('')
  const save = (list) => onPatch({ checklist: list })
  const add = () => {
    if (!text.trim()) return
    save([...steps, { text: text.trim(), done: false }]); setText('')
  }
  const full = steps.length >= 30
  return (
    <section aria-label="Preparation" style={COLUMN}>
      <Label>Preparation{steps.length ? ` · ${steps.filter((s) => s.done).length} of ${steps.length} done` : ''}</Label>
      {steps.length > 0 && (
        <ul style={{ margin: 0, padding: 0, listStyle: 'none', display: 'flex', flexDirection: 'column', gap: 4 }}>
          {steps.map((s, i) => (
            <li key={`${i}-${s.text}`} style={{ display: 'flex', alignItems: 'center', gap: 8, minHeight: 24 }}>
              <Check checked={s.done} onChange={() => save(steps.map((x, n) => (n === i ? { ...x, done: !x.done } : x)))} ariaLabel={s.text}
                label={<span title={s.text} style={s.done ? { color: 'var(--muted)', textDecoration: 'line-through' } : undefined}>{s.text}</span>} style={{ flex: 1 }} />
              <RemoveX title={`Remove ${s.text}`} onClick={() => save(steps.filter((_, n) => n !== i))} />
            </li>
          ))}
        </ul>
      )}
      <div style={{ display: 'flex', gap: 8 }}>
        <Input value={text} onChange={setText} maxLength={200} disabled={full} onKeyDown={(e) => { if (e.key === 'Enter') add() }}
          placeholder={full ? '30 steps is the most' : 'Add a step, e.g. Ask for a referral'} ariaLabel="New preparation step" style={{ flex: 1, minWidth: 0 }} />
        <Button as="button" variant="secondary" size="sm" disabled={!text.trim()} onClick={add} style={{ height: 32 }}>Add</Button>
      </div>
    </section>
  )
}

export function SentFiles({ app, onRecord, pushToast }) {
  const [busy, setBusy] = useState('')              // 'resume' | 'letter' | 'load' | 'save'
  const [options, setOptions] = useState(null)      // [[résumé id, name]] while picking
  const [pick, setPick] = useState('')
  const get = async (what) => {
    if (busy) return
    setBusy(what)
    try { saveBlob(await api.get(`/applications/${app.id}/submitted-${what}/pdf`, { responseType: 'blob' }), `${what}.pdf`) } catch (e) {
      console.error(e)
      const reason = await downloadErrorReason(e)
      pushToast({ kind: 'error', msg: 'Could not download the PDF. Try again.' + (reason ? ` ${reason}` : '') })
    } finally { setBusy('') }
  }
  const startPicking = async () => {
    setBusy('load')
    try {
      const { data } = await api.get('/resumes')
      const rows = (data || []).filter((r) => r.is_base || r.job_id === app.job_id)
      setOptions(rows.map((r) => [r.id, r.name])); setPick(app.tailored_resume_id || '')
    } catch (e) { console.error(e); pushToast({ kind: 'error', msg: 'Could not load your résumés. Try again.' }) } finally { setBusy('') }
  }
  const record = async () => {
    if (!pick || busy) return
    setBusy('save')
    if (await onRecord(pick)) setOptions(null)
    setBusy('')
  }
  const file = (kind, what, name) => (
    <div style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 0 }}>
      <span style={{ flex: 1, minWidth: 0, fontSize: 12.5, lineHeight: '18px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={name}>
        <span style={{ color: 'var(--muted)' }}>{kind}: </span>{name}
      </span>
      <Button as="button" variant="secondary" size="xs" busy={busy === what} ariaLabel={`Download the ${kind.toLowerCase()} you sent as PDF`} onClick={() => get(what)}>↓ PDF</Button>
    </div>
  )
  const { submitted_resume: resume, submitted_letter: letter } = app
  return (
    <section aria-label="What you sent" style={COLUMN}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <Label>What you sent</Label>
        {resume && !options && <Link onClick={startPicking} style={{ marginLeft: 'auto' }}>Change</Link>}
      </div>
      {(resume || letter) && (
        <Card style={{ padding: '10px 12px', display: 'flex', flexDirection: 'column', gap: 6, background: 'var(--bg)' }}>
          {resume && file('Résumé', 'resume', resume.name)}
          {letter && file('Cover letter', 'letter', letter.name || 'Cover letter')}
          <Helper>Kept as it was. Later edits do not change it.</Helper>
        </Card>
      )}
      {!resume && !options && (
        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '6px 12px' }}>
          <Helper style={{ flex: '1 1 180px' }}>No résumé is recorded for this application.</Helper>
          <Button as="button" variant="secondary" size="xs" busy={busy === 'load'} onClick={startPicking}>Record the résumé you sent</Button>
        </div>
      )}
      {options && (
        <Card style={{ padding: '10px 12px', display: 'flex', flexDirection: 'column', gap: 8, borderColor: 'var(--accent)' }}>
          {/* a row of its own: Select sizes itself as a flex item along the row */}
          <div style={{ display: 'flex' }}>
            <Select value={pick} options={options} onPick={setPick} width="100%" placeholder="Pick the résumé you sent" ariaLabel="Résumé you sent" emptyText="You have no résumés yet." />
          </div>
          <Helper>A copy is kept as it is now, with the job’s cover letter if there is one.</Helper>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 7 }}>
            <Button as="button" variant="secondary" size="xs" onClick={() => setOptions(null)}>Cancel</Button>
            <Button as="button" size="xs" disabled={!pick} busy={busy === 'save'} onClick={record}>Record</Button>
          </div>
        </Card>
      )}
    </section>
  )
}
