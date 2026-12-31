// The terms of a keyword search (Searches.jsx, new and edit form): a box that adds terms by
// Enter, comma or paste, and the list with an on/off switch, order and remove per term.
// All state is in the caller's draft: `terms`, `term_text` (typed, not added yet; Save adds it),
// `term_note` (what the last change did), `legacy_term` (the one stored text of a search
// without a list: shown whole, split only when the user asks).
import React, { useId, useRef, useState } from 'react'
import { Button, Helper, IconButton, Input, Label, Link, Mono, Switch } from '../ui'
import { MAX_TERMS, addTyped, cleanTerm, inOpenQuote, normalizeTerms, parseTerms } from '../searchTerms'

export default function TermsEditor({ d, set }) {
  const { terms, term_text: text, term_note: note } = d
  const [editing, setEditing] = useState(null)      // index of the term being retyped
  const [typed, setTyped] = useState('')
  const editOpen = useRef(false)                    // so the blur after Enter or Escape changes nothing
  const input = useRef(null)
  const list = useRef(null)
  const id = useId()
  const nOn = terms.filter((t) => t.enabled).length

  const say = (msg, bad = false) => ({ term_note: msg ? { text: msg, bad } : null })
  const add = (value) => {
    if (!parseTerms(value).length) { set({ term_text: '' }); return }
    const r = addTyped(terms, value)
    set({ terms: r.terms, term_text: r.rest, ...say(r.note, r.bad) })
  }
  const onChange = (v) => {
    // A comma at the end closes the term, unless it is inside an open quote.
    if (v.endsWith(',') && !inOpenQuote(v.slice(0, -1))) add(v)
    else set({ term_text: v })
  }
  const onKeyDown = (e) => {
    if (e.nativeEvent.isComposing) return
    if (e.key === 'Enter') { e.preventDefault(); add(text) }
    // The screen closes the whole form on Escape; here it only clears the box.
    else if (e.key === 'Escape') { e.stopPropagation(); if (text) set({ term_text: '' }) }
  }
  const onPaste = (e) => {
    const pasted = e.clipboardData?.getData('text') || ''
    const el = e.target
    const value = text.slice(0, el.selectionStart ?? text.length) + pasted + text.slice(el.selectionEnd ?? text.length)
    if (!/[\r\n]/.test(pasted.trim()) && parseTerms(value).length < 2) return     // one term: an ordinary paste
    e.preventDefault()
    add(value)
  }

  const change = (i, patch) => terms.map((t, k) => (k === i ? { ...t, ...patch } : t))
  const move = (i, by) => {
    const next = [...terms]
    next.splice(i + by, 0, next.splice(i, 1)[0])
    set({ terms: next, ...say(`“${terms[i].term}” is now ${i + by + 1} of ${terms.length}.`) })
  }
  const remove = (i) => {
    set({ terms: terms.filter((_, k) => k !== i), ...say(`Removed “${terms[i].term}”.`) })
    // The button that had the focus is gone: go to the next one, or back to the box.
    setTimeout(() => {
      const left = list.current?.querySelectorAll('[aria-label^="Remove "]') || []
      ;(left[Math.min(i, left.length - 1)] || input.current?.querySelector('input'))?.focus()
    }, 0)
  }
  const startEdit = (i) => { editOpen.current = true; setTyped(terms[i].term); setEditing(i) }
  const closeEdit = (i, refocus) => {
    editOpen.current = false
    setEditing(null)
    if (refocus) setTimeout(() => list.current?.querySelectorAll('[aria-label^="Change "]')[i]?.focus(), 0)
  }
  const finishEdit = (i, value, refocus) => {
    if (!editOpen.current) return
    closeEdit(i, refocus)
    const term = cleanTerm(value)
    if (!term || term === terms[i].term) return
    const next = change(i, { term })
    let error = null
    try { normalizeTerms([{ term, enabled: true }]) } catch (e) { error = e.message.replace('Search term 1', 'This term') }
    if (next.some((t, k) => k !== i && t.term.toLowerCase() === term.toLowerCase())) error = `“${term}” is already in the list`
    set(error ? say(`${error}. “${terms[i].term}” stays as it was.`, true) : { terms: next, ...say(`Changed to “${term}”.`) })
  }

  const parts = d.legacy_term && terms.length === 1 && terms[0].term === d.legacy_term ? parseTerms(d.legacy_term) : []
  const split = () => { const r = addTyped([], d.legacy_term); set({ terms: r.terms, term_text: r.rest, ...say(r.note, r.bad) }) }

  return (
    <div style={{ gridColumn: '1 / -1', display: 'flex', flexDirection: 'column', gap: 6, minWidth: 0 }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 8 }}>
        <Label htmlFor={id}>Search terms</Label>
        {terms.length > 0 && <Helper size="xs">{terms.length} of {MAX_TERMS}{nOn < terms.length ? `, ${nOn} on` : ''}</Helper>}
      </div>
      <div ref={input} style={{ display: 'flex', gap: 8 }}>
        <Input id={id} mono value={text} invalid={!!note?.bad} aria-describedby={`${id}-help ${id}-note`}
          placeholder="e.g. technical program manager" onChange={onChange} onKeyDown={onKeyDown} onPaste={onPaste} />
        <Button variant="secondary" size="sm" disabled={!text.trim()} style={{ height: 32 }}
          onClick={() => { add(text); input.current?.querySelector('input')?.focus() }}>Add</Button>
      </div>
      <span id={`${id}-help`}>
        <Helper size="xs">Press Enter or comma to add a term, or paste a list. Each term is searched on its own. To keep a comma inside a term, put it in double quotes.</Helper>
      </span>
      <div id={`${id}-note`} role="status" style={{ display: 'flex' }}>
        {note && <Helper style={note.bad ? { color: 'var(--bad)' } : undefined}>{note.text}</Helper>}
      </div>

      {terms.length > 0 && (
        <div ref={list} role="list" aria-label="Search terms in this search" className="v2-scroll"
          style={{ display: 'flex', flexDirection: 'column', maxHeight: 246, overflowY: 'auto', border: '1px solid var(--line)', borderRadius: 'var(--radius-cell)', background: 'var(--surface)' }}>
          {terms.map((t, i) => (
            <div key={t.term.toLowerCase()} role="listitem"
              style={{ flex: '0 0 auto', display: 'flex', alignItems: 'center', gap: 8, minHeight: 34, padding: '0 6px 0 10px', borderTop: i ? '1px solid var(--line-soft)' : 'none' }}>
              <Switch on={t.enabled} ariaLabel={`Search for “${t.term}”`} title={t.enabled ? 'On. Turn off to leave this term out.' : 'Off. Turn on to search for it.'}
                onChange={(v) => set({ terms: change(i, { enabled: v }), ...say(null) })} style={{ padding: 4 }} />
              {editing === i ? (
                <Input mono autoFocus value={typed} ariaLabel={`Change “${t.term}”`} onChange={setTyped} onBlur={() => finishEdit(i, typed)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.nativeEvent.isComposing) { e.preventDefault(); finishEdit(i, typed, true) }
                    else if (e.key === 'Escape') { e.stopPropagation(); closeEdit(i, true) }
                  }} style={{ height: 26, flex: 1 }} />
              ) : (
                <Helper mono onClick={() => startEdit(i)} title={`${t.term} (press to change)`} ariaLabel={`Change “${t.term}”`} className="v2-hover-accent-text"
                  style={{ flex: '0 1 auto', minWidth: 0, padding: '5px 6px', color: t.enabled ? 'var(--text)' : 'var(--muted)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{t.term}</Helper>
              )}
              {!t.enabled && <Mono size="sm" tone="muted" style={{ flex: '0 0 auto' }}>off</Mono>}
              <span style={{ marginLeft: 'auto', flex: '0 0 auto', display: 'flex' }}>
                <IconButton disabled={i === 0} onClick={() => move(i, -1)} title="Move up" ariaLabel={`Move “${t.term}” up`} style={{ fontSize: 9 }}>▲</IconButton>
                <IconButton disabled={i === terms.length - 1} onClick={() => move(i, 1)} title="Move down" ariaLabel={`Move “${t.term}” down`} style={{ fontSize: 9 }}>▼</IconButton>
                <IconButton onClick={() => remove(i)} title="Remove" ariaLabel={`Remove “${t.term}”`} style={{ fontSize: 11 }}>✕</IconButton>
              </span>
            </div>
          ))}
        </div>
      )}
      {parts.length > 1 && (
        <Helper>This is searched as one text, commas included. <Link onClick={split}>Split into {parts.length} terms</Link></Helper>
      )}
    </div>
  )
}
