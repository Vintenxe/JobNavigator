// Shared résumé-content editors. A Resume's `json_data` and a Persona's `resume_content` are the
// same shape, so /resumes/:id and /persona edit it with the *same* components.
//
// Real data is looser than the EMPTY skeleton (unknown keys, missing sections). Every mutation
// goes through mutate(), which deep-clones and writes one path, so unknown keys survive.
import React, { useState, useContext, useEffect, useLayoutEffect, useMemo, useRef } from 'react'
import { Band, Card, DashedAdd, Helper, Input, Label, MoveArrows, RemoveLink, RemoveX, SectionHead, Switch, Textarea } from '../ui'
import { moveItem } from '../resumeLayout'
import { bulletMarks } from '../resumeReview'
import { Suggestion } from './ResumeReview'

// The résumé sections' add-line IS ui.jsx's DashedAdd (accent ink · 1px dashed
// --dashadd-border · r6 · 11.5 · h28, `big` = 32/12/500) — re-exported under the
// same name so Persona/ResumeEditor keep importing it from here.
export { DashedAdd } from '../ui'

export const DANGEROUS = new Set(['__proto__', 'constructor', 'prototype'])
// Spread `kb(fn)` onto a span/div control to make it tabbable, announce a role, and fire
// the handler on Enter/Space. The focus ring is theme.css's `[tabindex="0"]:focus-visible`.
export const kb = (fn, role = 'button') => ({
  tabIndex: 0,
  role,
  onKeyDown: (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); fn(e) } },
})
export const EMPTY = { header: { name: '', contact_items: [] }, summary: '', experience: [], skills: {}, education: [], projects: [], publications: [] }
export const SECTION_ORDER = ['Header', 'Summary', 'Experience', 'Skills', 'Education', 'Projects', 'Publications']
// The résumé editor's sections: the page footer needs a job's title and company, so only a
// job-linked tailored copy gets the 'Settings' section (never a base, a freeform tailor or Persona).
export const resumeSectionNames = (doc) => (doc && !doc.is_base && doc.job_id ? [...SECTION_ORDER, 'Settings'] : SECTION_ORDER)

// Section counts for the collapsed header, from whichever sections exist.
export const sectionCounts = (data) => ({
  Experience: data.experience?.length || 0,
  Skills: Object.keys(data.skills || {}).length,
  Education: data.education?.length || 0,
  Projects: data.projects?.length || 0,
  Publications: data.publications?.length || 0,
})

// The two mutation helpers both screens use. `onData(next)` owns persistence.
export function makeMutators(data, onData) {
  const mutate = (fn) => { const d = JSON.parse(JSON.stringify(data || EMPTY)); fn(d); onData(d) }
  const setField = (path, val) => {
    const keys = String(path).split('.'); if (keys.some((k) => DANGEROUS.has(k))) return
    mutate((d) => { let o = d; for (let i = 0; i < keys.length - 1; i++) { if (o == null || typeof o !== 'object') return; o = o[keys[i]] } if (o && typeof o === 'object') o[keys[keys.length - 1]] = val })
  }
  return { mutate, setField }
}

// ── field primitives (v2-styled, with the **bold** shortcut) ─────────────────
export function Field({ label, value, onChange, placeholder, multiline, rows, flex }) {
  const boldKey = (e) => {
    if (!((e.ctrlKey || e.metaKey) && e.key === 'b')) return
    e.preventDefault()
    const ta = e.target, s = ta.selectionStart, en = ta.selectionEnd, t = ta.value
    if (s === en) return
    const sel = t.slice(s, en)
    if (t.slice(s - 2, s) === '**' && t.slice(en, en + 2) === '**') { onChange(t.slice(0, s - 2) + sel + t.slice(en + 2)); setTimeout(() => { ta.selectionStart = s - 2; ta.selectionEnd = en - 2 }, 0) }
    else { onChange(t.slice(0, s) + '**' + sel + '**' + t.slice(en)); setTimeout(() => { ta.selectionStart = s + 2; ta.selectionEnd = en + 2 }, 0) }
  }
  return (
    <label style={{ display: 'flex', flexDirection: 'column', gap: 3, flex: flex || undefined, minWidth: 0 }}>
      {label && <Helper size="xs">{label}</Helper>}
      {multiline
        ? <Textarea value={value || ''} onChange={onChange} onKeyDown={boldKey} placeholder={placeholder} rows={rows || 3} />
        : <Input value={value || ''} onChange={onChange} placeholder={placeholder} />}
    </label>
  )
}
// Bullet text: borderless auto-growing textarea so a bullet reads as flowing text (the row
// supplies the border/highlight). Default line-height is 19px so bullet rows stay on whole pixels.
export function BulletText({ value, onChange, placeholder, bold, lh, ariaLabel }) {
  const ref = useRef(null)
  const fit = () => { const el = ref.current; if (el) { el.style.height = 'auto'; el.style.height = el.scrollHeight + 'px' } }
  // Measure after layout (useLayoutEffect, not useEffect), and again on resize — otherwise
  // long text can be measured at a pre-layout width and get stuck clipped to one line.
  useLayoutEffect(fit, [value])
  useEffect(() => {
    const el = ref.current
    if (!el || typeof ResizeObserver === 'undefined') return undefined
    const ro = new ResizeObserver(fit); ro.observe(el)
    return () => ro.disconnect()
  }, [])
  const boldKey = (e) => {
    if (!((e.ctrlKey || e.metaKey) && e.key === 'b')) return
    e.preventDefault()
    const ta = e.target, s = ta.selectionStart, en = ta.selectionEnd, t = ta.value
    if (s === en) return
    const sel = t.slice(s, en)
    if (t.slice(s - 2, s) === '**' && t.slice(en, en + 2) === '**') { onChange(t.slice(0, s - 2) + sel + t.slice(en + 2)); setTimeout(() => { ta.selectionStart = s - 2; ta.selectionEnd = en - 2 }, 0) }
    else { onChange(t.slice(0, s) + '**' + sel + '**' + t.slice(en)); setTimeout(() => { ta.selectionStart = s + 2; ta.selectionEnd = en + 2 }, 0) }
  }
  // ui: keep — a bullet is flowing text, not a field; the row around it supplies the box.
  return <textarea ref={ref} value={value || ''} onChange={(e) => onChange(e.target.value)} onInput={fit} onKeyDown={boldKey} rows={1} placeholder={placeholder} aria-label={ariaLabel}
    style={{ flex: 1, minWidth: 0, border: 'none', background: 'transparent', resize: 'none', outline: 'none', fontFamily: 'var(--sans)', fontSize: 12.5, lineHeight: lh || '19px', color: bold ? 'var(--text)' : 'var(--text-2)', fontWeight: bold ? 600 : 400, padding: 0, overflow: 'hidden' }} />
}
// The worded remove and the ✕ live in ui.jsx; re-exported so Persona/ResumeEditor
// keep importing them from this file.
export { RemoveLink, RemoveX } from '../ui'
// Removals are undoable, never confirmed. `mutate` closes over stale render data, so keep the
// live one in a ref; `onRemoved(label, restore)` is the toast host — without it, removal is immediate.
export function useUndoRemove(mutate, onRemoved) {
  const live = useRef(mutate)
  live.current = mutate
  return (label, remove, restore) => { mutate(remove); onRemoved?.(label, () => live.current(restore)) }
}
// Says a change out loud to a screen reader; SectionList provides it for a whole screen.
export const AnnounceContext = React.createContext(() => {})

// The ▲▼ pair of a list whose rows are drawn by position. A move swaps the content under the
// buttons, so the focus is put on the row that moved: pressing ▲ twice moves one row twice.
// Put `box` on an element around the list. `id` names the list, `label` one row of it.
// `say` is for the component that provides the announcer itself.
export function useMoves(say) {
  const given = useContext(AnnounceContext)
  const announce = say || given
  const box = useRef(null)
  const want = useRef(null)
  useLayoutEffect(() => {
    if (!want.current) return
    const [id, dir] = want.current
    want.current = null
    const at = (d) => [...(box.current?.querySelectorAll('[data-move]') || [])].find((el) => el.dataset.move === `${id}:${d}`)
    const el = at(dir)
    ;(el?.getAttribute('aria-disabled') ? at(dir === 'up' ? 'down' : 'up') : el)?.focus()   // at the end of the list only the way back is left
  })
  const arrows = ({ id, i, n, label, onMove, style }) => {
    const go = (dir) => () => {
      const to = i + (dir === 'up' ? -1 : 1)
      want.current = [`${id}-${to}`, dir]
      onMove(to)
      announce(`Moved ${label} to position ${to + 1} of ${n}.`)
    }
    return <MoveArrows label={label} moveId={`${id}-${i}`} upOff={i === 0} downOff={i === n - 1} onUp={go('up')} onDown={go('down')} style={style} />
  }
  return { box, arrows }
}
// ↩ beside a text tailoring changed: puts the base text back.
const Revert = ({ onClick, label }) => (
  <span onClick={onClick} {...kb(onClick)} className="v2-tight" title="Put the base text back" aria-label={`Put the base text back: ${label}`}
    style={{ flex: '0 0 auto', fontSize: 11, color: 'var(--warn)', cursor: 'pointer', fontWeight: 500, lineHeight: '19px' }}>↩</span>
)
// The bullets of a role, a project or an added entry. `at(d)` finds their owner in a draft of the
// document, `of` names it for a screen reader, `marks` flags what tailoring changed.
export function BulletRows({ bullets, at, of, listId, mutate, onRemoved, marks, addLabel = '+ Add bullet', children }) {
  const undoRemove = useUndoRemove(mutate, onRemoved)
  const moves = useMoves()
  const rows = bullets || []
  return (
    <div ref={moves.box} style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
      {rows.map((b, bi) => {
        const m = marks?.[bi]
        const label = `bullet ${bi + 1} of ${of}`
        return (
          /* ui: keep — a field-shaped prose row (r6), not a card */
          <div key={bi} className="v2-fieldwrap" style={{ display: 'flex', alignItems: 'flex-start', gap: 8, padding: '8px 10px', border: `1px solid ${m ? 'var(--change-soft)' : 'var(--line)'}`, background: m ? 'var(--change-bg)' : 'var(--surface)', boxShadow: m ? 'var(--change-edge)' : undefined, borderRadius: 'var(--radius-field)' }}>
            {rows.length > 1 && moves.arrows({ id: listId, i: bi, n: rows.length, label, onMove: (to) => mutate((d) => moveItem(at(d).bullets, bi, to)), style: { width: 14, textAlign: 'center', lineHeight: '9px' } })}
            <span title={!m ? '' : m.kind === 'added' ? 'Added by tailoring' : 'Changed by tailoring'} style={{ flex: '0 0 auto', color: m ? 'var(--ai)' : 'var(--muted)', fontSize: 11, lineHeight: '19px' }}>{m ? '✦' : '—'}</span>
            <BulletText value={b} ariaLabel={label} onChange={(v) => mutate((d) => { at(d).bullets[bi] = v })} />
            {m?.kind === 'changed' && <Revert label={label} onClick={() => mutate((d) => { at(d).bullets[bi] = m.base })} />}
            <RemoveX size={10} lh="19px" title={`Remove ${label}`} onClick={() => undoRemove('Removed bullet',
              (d) => at(d).bullets.splice(bi, 1),
              (d) => { const o = at(d); if (o) (o.bullets = o.bullets || []).splice(bi, 0, b) })} />
          </div>
        )
      })}
      {children}
      <DashedAdd onClick={() => mutate((d) => { const o = at(d); (o.bullets = o.bullets || []).push('') })}>{addLabel}</DashedAdd>
    </div>
  )
}
// The vertical rule separating the two halves of an editor's context band: a 1×11
// block in --edge. One shared component so the two bands cannot drift apart.
export const BandRule = () => (
  <span aria-hidden="true" style={{ display: 'inline-block', width: 1, height: 11, margin: '0 9px', verticalAlign: 'middle', alignSelf: 'center', background: 'var(--edge)' }} />
)
// `note` is the second line. It defaults to the résumé PDF wording; Persona
// overrides it, since its resume_content is a source pool that never prints.
export const EmptyState = ({ what, note }) => (
  <Band interactive={false} style={{ padding: '16px 12px', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 5 }}>
    <span style={{ fontSize: 12.5, lineHeight: '18px', color: 'var(--text-2)' }}>No {what} yet</span>
    <Helper style={{ textAlign: 'center' }}>{note || 'Empty sections are left out of the PDF.'}</Helper>
  </Band>
)
// MenuHead / MenuItem used to be declared here too. There is now one of each,
// in ui.jsx — the résumé editor imports them straight from '../ui'.
export const MicroField = ({ label, value, onChange, placeholder }) => (
  <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
    <Label>{label}</Label>
    <Input value={value || ''} onChange={onChange} placeholder={placeholder} ariaLabel={label} />
  </div>
)

// The collapsible section card shared by both screens. `meta` is the optional
// right-aligned note (ResumeEditor's "● changed by tailoring"). `lead` and `controls` sit beside the
// head and not in it: the head is itself a button, so a control inside it would also open and close
// the section. `below` is a line under the head that shows whether the section is open or not.
export function SectionShell({ name, count, open, onToggle, meta, lead, controls, below, children }) {
  return (
    <Card style={{ padding: 0, display: 'flex', flexDirection: 'column' }}>
      <div style={{ display: 'flex', alignItems: 'center', minWidth: 0 }}>
        {lead}
        <SectionHead card open={!!open} onToggle={onToggle} style={{ flex: 1, minWidth: 0, padding: lead ? '10px 8px 10px 4px' : '10px 14px' }}>
          {/* the note beside it gives way first: the name is what the row is for */}
          <span style={{ display: 'inline-flex', alignItems: 'baseline', gap: 6, flex: '0 0 auto', maxWidth: '80%' }}>
            <span style={{ fontSize: 13, fontWeight: 600, minWidth: 0, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{name}</span>
            {count != null && <Helper>({count})</Helper>}
          </span>
          {meta}
        </SectionHead>
        {controls}
      </div>
      {below}
      {open && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10, padding: '4px 14px 14px', borderTop: '1px solid var(--line-soft)' }}>
          {children}
        </div>
      )}
    </Card>
  )
}

// Renders the right section editor for a SECTION_ORDER name. Tailoring props are
// optional — Persona passes none, so nothing renders as changed.
export function SectionEditor({ name, data, setField, mutate, baseData, emptyNote, pageHint = true, onError, onRemoved }) {
  switch (name) {
    case 'Header': return <HeaderEditor data={data} setField={setField} mutate={mutate} onRemoved={onRemoved} />
    case 'Summary': return <SummaryEditor pageHint={pageHint} data={data} setField={setField} baseSummary={baseData?.summary} />
    case 'Experience': return <ExperienceEditor emptyNote={emptyNote} data={data} setField={setField} mutate={mutate} baseExp={baseData?.experience} onRemoved={onRemoved} />
    case 'Skills': return <SkillsEditor emptyNote={emptyNote} data={data} mutate={mutate} baseSkills={baseData?.skills} onError={onError} onRemoved={onRemoved} />
    case 'Education': return <EducationEditor emptyNote={emptyNote} data={data} setField={setField} mutate={mutate} onRemoved={onRemoved} />
    case 'Projects': return <ProjectsEditor emptyNote={emptyNote} data={data} setField={setField} mutate={mutate} onRemoved={onRemoved} />
    case 'Publications': return <PublicationsEditor emptyNote={emptyNote} data={data} setField={setField} mutate={mutate} onRemoved={onRemoved} />
    case 'Settings': return <SettingsEditor data={data} setField={setField} />
    default: return null
  }
}

// Résumé-only, never in SECTION_ORDER or Persona: ResumeEditor appends it for a job-linked
// tailored copy. The footer (from #24, by @mrAlishah) is opt-in: only `footer_enabled === true`
// prints it (PDF and Word), so a copy without the key exports without one.
export function SettingsEditor({ data, setField }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6, paddingTop: 10 }}>
      <Switch on={data.footer_enabled === true} onChange={(v) => setField('footer_enabled', v)} label="Page footer"
        title="Print your name, the job title and the company at the foot of every page of this résumé's PDF and Word downloads." />
      <Helper>Adds “name - job title - company” in small type at the foot of every page.</Helper>
    </div>
  )
}

export function HeaderEditor({ data, setField, mutate, onRemoved }) {
  const items = data.header?.contact_items || []
  const undoRemove = useUndoRemove(mutate, onRemoved)
  // A Persona's resume_content has no `header` after an import, and setField() will not invent
  // the missing branch, so name/title go through mutate() and create it here.
  const setHeader = (key, v) => mutate((d) => {
    if (!d.header || typeof d.header !== 'object') d.header = { contact_items: [] }
    d.header[key] = v
  })
  const moves = useMoves()
  const arrows = (i) => moves.arrows({ id: 'contact', i, n: items.length, label: `contact item ${i + 1}`, onMove: (to) => mutate((d) => moveItem(d.header.contact_items, i, to)) })
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10, paddingTop: 10 }}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
        <Label>Full name</Label>
        <Input value={data.header?.name || ''} onChange={(v) => setHeader('name', v)} ariaLabel="Full name" />
      </div>
      {/* header.title round-trips through the API and prints in the templates.
          Optional: an empty value renders nothing at all in the PDF. */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
        <Label>Title</Label>
        <Input value={data.header?.title || ''} onChange={(v) => setHeader('title', v)} placeholder="Headline, e.g. Senior Product Manager" ariaLabel="Title" />
      </div>
      <div ref={moves.box} style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        <div style={{ display: 'flex', alignItems: 'baseline', gap: 8 }}>
          <Label>Contact items</Label>
          <Helper size="xs" style={{ marginLeft: 'auto' }}>text · link · stub</Helper>
        </div>
        {items.map((it, i) => {
          const showStub = it.url && !it.url.startsWith('mailto:')
          return (
            <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <div style={{ flex: '45 1 0', minWidth: 0, display: 'flex', alignItems: 'center', gap: 6 }}>   {/* controls + text: 45 % of the row */}
              {arrows(i)}
              <Input value={it.text || ''} onChange={(v) => setField(`header.contact_items.${i}.text`, v)} placeholder="Display text" ariaLabel="Contact item text" style={{ flex: 1, minWidth: 0 }} />
              </div>
              <div style={{ flex: '55 1 0', minWidth: 0, display: 'flex', alignItems: 'center', gap: 6 }}>   {/* url + stub: 55 % */}
              <Input value={it.url || ''} onChange={(v) => setField(`header.contact_items.${i}.url`, v)} placeholder="URL (optional)" ariaLabel="Contact item URL" style={{ flex: 1, minWidth: 0 }} />
              {showStub && <Input value={it.stub || ''} onChange={(v) => setField(`header.contact_items.${i}.stub`, v)} placeholder="id" mono ariaLabel="Tracked link stub" title="Short stub used in the tracked link, e.g. l, w, gh" style={{ flex: '0 0 34px', padding: '0 6px', textAlign: 'center' }} />}
              <RemoveX title={`Remove contact item ${i + 1}`} onClick={() => undoRemove('Removed contact item',
                (d) => d.header.contact_items.splice(i, 1),
                (d) => { d.header = d.header || {}; (d.header.contact_items = d.header.contact_items || []).splice(i, 0, it) })} />
              </div>
            </div>
          )
        })}
        <DashedAdd onClick={() => mutate((d) => { d.header = d.header || { contact_items: [] }; (d.header.contact_items = d.header.contact_items || []).push({ text: '', url: '' }) })}>+ Add contact item</DashedAdd>
      </div>
    </div>
  )
}
export function ExperienceEditor({ emptyNote, data, setField, mutate, baseExp, onRemoved }) {
  const exp = data.experience || []
  const undoRemove = useUndoRemove(mutate, onRemoved)
  const moves = useMoves()
  const [open, setOpen] = useState(() => new Set([0]))   // first entry open by default
  const marks = useMemo(() => bulletMarks(baseExp, exp), [baseExp, exp])   // eslint-disable-line react-hooks/exhaustive-deps
  const toggle = (i) => setOpen((p) => { const n = new Set(p); n.has(i) ? n.delete(i) : n.add(i); return n })
  const moveRole = (i, to) => {
    mutate((d) => moveItem(d.experience, i, to))
    // an open role stays open in its new place
    setOpen((p) => { const n = new Set(p); for (const [a, b] of [[i, to], [to, i]]) p.has(a) ? n.add(b) : n.delete(b); return n })
  }
  return (
    <div ref={moves.box} style={{ display: 'flex', flexDirection: 'column', gap: 9, paddingTop: 10 }}>
      {exp.map((e, i) => {
        const questions = e.suggested_bullets || []
        const ch = marks[i]?.some(Boolean) || questions.length > 0
        const isOpen = open.has(i), nb = (e.bullets || []).length
        const who = e.company || e.title || `role ${i + 1}`
        return (
          // Containers are never tinted — only the prose rows inside them are; the header's
          // ● flags unreviewed changes, and bullet rows carry the --change-soft/--change-bg treatment.
          <Card key={i} style={{ padding: 0, display: 'flex', flexDirection: 'column' }}>
            <div style={{ display: 'flex', alignItems: 'center', minWidth: 0 }}>
              {/* explicit integer line-height: at the inherited 1.5, 12.5px lands this row (and
                  every row below it) on a half pixel, where Chrome rounds 1px borders away */}
              <SectionHead card open={isOpen} onToggle={() => toggle(i)} style={{ flex: 1, minWidth: 0, alignItems: 'baseline', padding: '9px 11px' }}>
                <span style={{ flex: '0 1 auto', minWidth: 0, fontSize: 12.5, fontWeight: 600, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{e.title || 'Untitled role'}</span>
                <span style={{ flex: '0 1 auto', minWidth: 0, fontSize: 12, color: 'var(--text-2)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{e.company}</span>
                <Helper style={{ flex: '0 0 auto', marginLeft: 'auto' }}>{e.date}</Helper>
                <Helper style={{ flex: '0 0 auto' }}>{nb} bullet{nb === 1 ? '' : 's'}</Helper>
                {/* lineHeight 1: this head is baseline-aligned, so a 10px glyph on the row's
                    18px line-height would ride a font-dependent baseline offset */}
                {ch && <span title="Has tailoring changes" style={{ flex: '0 0 auto', fontSize: 10, lineHeight: 1, color: 'var(--warn)' }}>●</span>}
              </SectionHead>
              {exp.length > 1 && moves.arrows({ id: 'role', i, n: exp.length, label: `role ${[e.title, e.company].filter(Boolean).join(', ') || i + 1}`, onMove: (to) => moveRole(i, to), style: { padding: '0 11px 0 3px' } })}
            </div>
            {isOpen && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8, padding: '2px 11px 11px', borderTop: '1px solid var(--line-soft)' }}>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 7, paddingTop: 9 }}>
                  <Field label="Company" value={e.company} onChange={(v) => setField(`experience.${i}.company`, v)} />
                  <Field label="Title" value={e.title} onChange={(v) => setField(`experience.${i}.title`, v)} />
                  <Field label="Location" value={e.location} onChange={(v) => setField(`experience.${i}.location`, v)} />
                  <Field label="Date" value={e.date} onChange={(v) => setField(`experience.${i}.date`, v)} placeholder="Jan 2022 – Present" />
                </div>
                <Field label="Description" value={e.description} onChange={(v) => setField(`experience.${i}.description`, v)} placeholder="Optional role description" />
                <BulletRows bullets={e.bullets} at={(d) => d.experience[i]} of={who} listId={`role${i}`} mutate={mutate} onRemoved={onRemoved} marks={marks[i]}>
                  {questions.map((sb, k) => (
                    <InlineSuggestion key={`${k}${sb}`} text={sb} of={who}
                      onAnswer={(own) => mutate((d) => { const r = d.experience[i]; (r.bullets = r.bullets || []).push(own); r.suggested_bullets.splice(k, 1) })}
                      onDismiss={() => undoRemove('Removed question',
                        (d) => d.experience[i].suggested_bullets.splice(k, 1),
                        (d) => { const r = d.experience[i]; if (r) (r.suggested_bullets = r.suggested_bullets || []).splice(k, 0, sb) })} />
                  ))}
                </BulletRows>
                <div style={{ display: 'flex', justifyContent: 'flex-end' }}><RemoveLink onClick={() => undoRemove('Removed role',
                  (d) => d.experience.splice(i, 1),
                  (d) => { d.experience = d.experience || []; d.experience.splice(i, 0, e) })}>Remove role</RemoveLink></div>
              </div>
            )}
          </Card>
        )
      })}
      {exp.length === 0 && <EmptyState note={emptyNote} what="experience" />}
      <DashedAdd big onClick={() => mutate((d) => { d.experience = d.experience || []; d.experience.push({ company: '', title: '', location: '', date: '', description: '', bullets: [] }) })}>+ Add experience</DashedAdd>
    </div>
  )
}
// A question tailoring left on a role, answered where it stands. The same card as in the review.
function InlineSuggestion({ text, of, onAnswer, onDismiss }) {
  const [own, setOwn] = useState(undefined)
  return <Suggestion text={text} of={of} value={own} onValue={setOwn} onAdd={() => onAnswer(own.trim())} onDismiss={onDismiss} />
}
// Summary as a marked row (tailoring ✦/— + revert + highlight) with a char-count meta
export function SummaryEditor({ data, setField, baseSummary, pageHint = true }) {
  const txt = data.summary || ''
  const changed = baseSummary != null && baseSummary !== txt
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6, paddingTop: 10 }}>
      {/* ui: keep — the summary is one field-shaped prose row (r6), not a card */}
      <div className="v2-fieldwrap" style={{ display: 'flex', alignItems: 'flex-start', gap: 8, padding: '9px 11px', border: `1px solid ${changed ? 'var(--change-soft)' : 'var(--line)'}`, background: changed ? 'var(--change-bg)' : 'var(--surface)', boxShadow: changed ? 'var(--change-edge)' : undefined, borderRadius: 'var(--radius-field)' }}>
        <span title={changed ? 'Changed by tailoring' : ''} style={{ flex: '0 0 auto', color: changed ? 'var(--ai)' : 'var(--muted)', fontSize: 11, lineHeight: '19px' }}>{changed ? '✦' : '—'}</span>
        <BulletText value={txt} ariaLabel="Summary" onChange={(v) => setField('summary', v)} />
        {changed && <Revert label="summary" onClick={() => setField('summary', baseSummary)} />}
      </div>
      <Helper size="xs">{txt.length} characters</Helper>
    </div>
  )
}

// Skills: fixed-width category + value with tailoring ✦/revert/highlight when changed
export function SkillsEditor({ emptyNote, data, mutate, baseSkills, onError, onRemoved }) {
  const entries = Object.entries(data.skills || {})
  const undoRemove = useUndoRemove(mutate, onRemoved)
  // A category name is user text, so the dotted-path setField would silently drop writes
  // to a category containing a "." (".NET", "Node.js"). Write the key directly instead.
  const setVal = (k, v) => { if (DANGEROUS.has(k)) return; mutate((d) => { d.skills = d.skills || {}; d.skills[k] = v }) }
  // Refuse a rename onto an existing category (would silently overwrite its values) and a
  // blank name; the caller reverts the uncontrolled input.
  const rename = (oldK, newK) => {
    if (oldK === newK) return true
    if (!newK.trim()) { onError?.('A skills category needs a name.'); return false }
    if (DANGEROUS.has(newK)) { onError?.(`“${newK}” can’t be used as a category name.`); return false }
    if (Object.prototype.hasOwnProperty.call(data.skills || {}, newK)) { onError?.(`“${newK}” already exists — renaming onto it would erase its values.`); return false }
    mutate((d) => { const ns = {}; for (const [k, v] of Object.entries(d.skills)) ns[k === oldK ? newK : k] = v; d.skills = ns })
    return true
  }
  const moves = useMoves()
  const liveRename = useRef(rename)
  liveRename.current = rename
  const arrows = (k, i) => moves.arrows({ id: 'skill', i, n: entries.length, label: `skill row ${k}`, onMove: (to) => mutate((d) => { const e = Object.entries(d.skills); moveItem(e, i, to); d.skills = Object.fromEntries(e) }) })
  return (
    <div ref={moves.box} style={{ display: 'flex', flexDirection: 'column', gap: 6, paddingTop: 10 }}>
      {entries.map(([k, v], ei) => {
        const changed = baseSkills != null && (k in baseSkills) && String(baseSkills[k] || '') !== String(v || '')
        const added = baseSkills != null && !(k in baseSkills)
        const marked = changed || added
        return (
          // Keyed by position, not by category name — a name key would remount the
          // input and steal the caret on every debounced rename commit.
          <div key={ei} style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            {arrows(k, ei)}
            <CategoryName name={k} rename={liveRename} />
            {/* --change-bg fill is reserved for tailored prose (experience bullets, summary);
                a skills row keeps its field colour and signals via ✦ + --change-soft border. */}
            {/* ui: keep — a *field* box (h29 · r6), not a card */}
            <div className="v2-fieldwrap" style={{ flex: 1, minWidth: 0, display: 'flex', alignItems: 'center', gap: 6, height: 29, padding: '0 9px', border: `1px solid ${marked ? 'var(--change-soft)' : 'var(--edge)'}`, background: 'var(--surface-2)', boxShadow: marked ? 'var(--change-edge)' : undefined, borderRadius: 'var(--radius-field)' }}>
              {marked && <span title={added ? 'Added by tailoring' : 'Changed by tailoring'} style={{ flex: '0 0 auto', color: 'var(--ai)', fontSize: 10 }}>✦</span>}
              {/* ui: keep — bare input inside the row's own bordered box, not a field */}
              <input value={v} onChange={(e) => setVal(k, e.target.value)} placeholder="Skill values…" aria-label={`Skills in ${k}`} style={{ flex: 1, minWidth: 0, border: 'none', background: 'transparent', outline: 'none', fontSize: 12, color: 'var(--text-2)', fontFamily: 'var(--sans)' }} />
              {/* --change-ink, not --good: this mark means "tailoring added it", and the
                  two are the same colour in the default palette but not in a theme
                  whose tailoring tint is its own (saas: violet). */}
              {added && <span title="Added by tailoring" style={{ flex: '0 0 auto', padding: '1px 6px', borderRadius: 'var(--radius-inline)', background: 'var(--change-soft)', color: 'var(--change-ink)', fontSize: 11, fontWeight: 500 }}>added</span>}
              {changed && <Revert label={`skills in ${k}`} onClick={() => setVal(k, baseSkills[k])} />}
            </div>
            {/* restore rebuilds the key order so the row comes back where it was */}
            <RemoveX title={`Remove skill row ${k}`} onClick={() => undoRemove('Removed skill category',
              (d) => { delete d.skills[k] },
              (d) => { const en = Object.entries(d.skills || {}); en.splice(ei, 0, [k, v]); d.skills = Object.fromEntries(en) })} />
          </div>
        )
      })}
      {entries.length === 0 && <EmptyState note={emptyNote} what="skills" />}
      <DashedAdd onClick={() => mutate((d) => { d.skills = d.skills || {}; d.skills[`Skill ${Object.keys(d.skills).length + 1}`] = '' })}>+ Add skill row</DashedAdd>
    </div>
  )
}
// Same 500ms trailing debounce as the rest of the screen, with the rename-collision refusal
// intact: a refused name snaps back to the stored one. Blur flushes any pending rename immediately.
function CategoryName({ name, rename }) {
  const [draft, setDraft] = useState(name)
  const timer = useRef(null)
  useEffect(() => { setDraft(name) }, [name])
  useEffect(() => () => clearTimeout(timer.current), [])
  const commit = (v) => { clearTimeout(timer.current); if (v !== name && !rename.current(name, v)) setDraft(name) }
  return (
    <Input value={draft} placeholder="Category" ariaLabel="Skill category"
      onChange={(v) => { setDraft(v); clearTimeout(timer.current); timer.current = setTimeout(() => commit(v), 500) }}
      onBlur={() => commit(draft)}
      style={{ flex: '0 0 118px', fontWeight: 500 }} />
  )
}
// The foot of an entry card: its ▲▼ on the left, its remove on the right.
export const EntryFoot = ({ arrows, children }) => (
  <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
    {arrows}
    <span style={{ marginLeft: 'auto' }}>{children}</span>
  </div>
)
export function EducationEditor({ emptyNote, data, setField, mutate, onRemoved }) {
  const undoRemove = useUndoRemove(mutate, onRemoved)
  const moves = useMoves()
  return (
    <div ref={moves.box} style={{ display: 'flex', flexDirection: 'column', gap: 9, paddingTop: 10 }}>
      {(data.education || []).map((e, i, all) => (
        <Card key={i} style={{ padding: 11, display: 'flex', flexDirection: 'column', gap: 8 }}>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 7 }}>
            <MicroField label="School" value={e.school} onChange={(v) => setField(`education.${i}.school`, v)} />
            <MicroField label="Location" value={e.location} onChange={(v) => setField(`education.${i}.location`, v)} />
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 7 }}>
            <MicroField label="Degree" value={e.degree} onChange={(v) => setField(`education.${i}.degree`, v)} />
            <MicroField label="Years" value={e.years} onChange={(v) => setField(`education.${i}.years`, v)} placeholder="2015 – 2019" />
          </div>
          {e.years ? <Helper size="xs">Years are read by scoring. The PDF and Word files leave them out.</Helper> : null}
          <EntryFoot arrows={all.length > 1 && moves.arrows({ id: 'education', i, n: all.length, label: `education ${e.school || i + 1}`, onMove: (to) => mutate((d) => moveItem(d.education, i, to)) })}>
            <RemoveLink onClick={() => undoRemove('Removed education entry',
              (d) => d.education.splice(i, 1),
              (d) => { d.education = d.education || []; d.education.splice(i, 0, e) })} />
          </EntryFoot>
        </Card>
      ))}
      {(data.education || []).length === 0 && <EmptyState note={emptyNote} what="education" />}
      <DashedAdd big onClick={() => mutate((d) => { d.education = d.education || []; d.education.push({ school: '', location: '', degree: '' }) })}>+ Add education</DashedAdd>
    </div>
  )
}
export function ProjectsEditor({ emptyNote, data, setField, mutate, onRemoved }) {
  const undoRemove = useUndoRemove(mutate, onRemoved)
  const moves = useMoves()
  return (
    <div ref={moves.box} style={{ display: 'flex', flexDirection: 'column', gap: 9, paddingTop: 10 }}>
      {(data.projects || []).map((p, i, all) => (
        <Card key={i} style={{ padding: 11, display: 'flex', flexDirection: 'column', gap: 8 }}>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 7 }}>
            <MicroField label="Name" value={p.name} onChange={(v) => setField(`projects.${i}.name`, v)} />
            <MicroField label="URL" value={p.url} onChange={(v) => setField(`projects.${i}.url`, v)} />
          </div>
          <MicroField label="Description" value={p.description} onChange={(v) => setField(`projects.${i}.description`, v)} />
          <Label>Bullets</Label>
          <BulletRows bullets={p.bullets} at={(d) => d.projects[i]} of={p.name || `project ${i + 1}`} listId={`project${i}`} mutate={mutate} onRemoved={onRemoved} />
          <EntryFoot arrows={all.length > 1 && moves.arrows({ id: 'project', i, n: all.length, label: `project ${p.name || i + 1}`, onMove: (to) => mutate((d) => moveItem(d.projects, i, to)) })}>
            <RemoveLink onClick={() => undoRemove('Removed project',
              (d) => d.projects.splice(i, 1),
              (d) => { d.projects = d.projects || []; d.projects.splice(i, 0, p) })}>Remove project</RemoveLink>
          </EntryFoot>
        </Card>
      ))}
      {(data.projects || []).length === 0 && <EmptyState note={emptyNote} what="projects" />}
      <DashedAdd big onClick={() => mutate((d) => { d.projects = d.projects || []; d.projects.push({ name: '', description: '', url: '', bullets: [] }) })}>+ Add project</DashedAdd>
    </div>
  )
}
export function PublicationsEditor({ emptyNote, data, setField, mutate, onRemoved }) {
  const pubs = data.publications || []
  const undoRemove = useUndoRemove(mutate, onRemoved)
  const moves = useMoves()
  return (
    <div ref={moves.box} style={{ display: 'flex', flexDirection: 'column', gap: 8, paddingTop: 10 }}>
      {pubs.length === 0 ? <EmptyState note={emptyNote} what="publications" /> : pubs.map((p, i) => (
        <Card key={i} style={{ padding: 11, display: 'flex', flexDirection: 'column', gap: 8 }}>
          <MicroField label="Title" value={p.title} onChange={(v) => setField(`publications.${i}.title`, v)} />
          <MicroField label="Description" value={p.description} onChange={(v) => setField(`publications.${i}.description`, v)} />
          <EntryFoot arrows={pubs.length > 1 && moves.arrows({ id: 'publication', i, n: pubs.length, label: `publication ${p.title || i + 1}`, onMove: (to) => mutate((d) => moveItem(d.publications, i, to)) })}>
            <RemoveLink onClick={() => undoRemove('Removed publication',
              (d) => d.publications.splice(i, 1),
              (d) => { d.publications = d.publications || []; d.publications.splice(i, 0, p) })} />
          </EntryFoot>
        </Card>
      ))}
      <DashedAdd big onClick={() => mutate((d) => { d.publications = d.publications || []; d.publications.push({ title: '', description: '' }) })}>+ Add publication</DashedAdd>
    </div>
  )
}
