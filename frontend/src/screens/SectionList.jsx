// The sections of a résumé document as the user arranges them, for the résumé editor and the
// Persona alike: order, names, hidden ones, and sections the user added.
// Which sections there are comes from resumeLayout.js; what is in the built-in ones is edited by
// ResumeSections.jsx.
import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { DragDropContext, Draggable, Droppable } from '@hello-pangea/dnd'
import { useEscape } from '../hooks'
import {
  addCustomSection, customSection, isReordered, MAX_CUSTOM_SECTIONS, MAX_ITEMS, MAX_LABEL, moveItem, moveSection,
  newId, newItem, removeCustomSection, renameSection, resetOrder, resolveSections, setHidden,
} from '../resumeLayout'
import { Button, Card, DashedAdd, GripGlyph, Helper, IconButton, Input, Label, Link, Menu, MenuItem, RemoveLink, Tag, VisuallyHidden } from '../ui'
import { AnnounceContext, BulletRows, EntryFoot, Field, MicroField, SectionEditor, SectionShell, sectionCounts, useMoves, useUndoRemove } from './ResumeSections'

const DRAG_HELP = 'Press Space to pick the section up, the arrow keys to move it, Space to drop it, Escape to leave it where it was. The arrow buttons after its name move it too.'

// `open` holds the open sections: a built-in one by its English name (as it always was stored), an
// added one by its id. `changed` has a few words for each section id tailoring touched.
// `hiddenNote` says where a hidden section is left out. `askConfirm` takes ConfirmDialog's props. `children` follows the list.
export default function SectionList({
  data, mutate, setField, baseData, open, onToggle, changed, hiddenNote, emptyNote, pageHint, onError, onRemoved, askConfirm, children,
}) {
  const sections = resolveSections(data)
  const counts = sectionCounts(data)
  const [said, setSaid] = useState('')
  // the same words twice are only read twice when the text differs
  const say = useCallback((msg) => setSaid((p) => (p === msg ? `${msg}\u00a0` : msg)), [])
  const [renaming, setRenaming] = useState(null)
  const [menu, setMenu] = useState(null)
  const [adding, setAdding] = useState(false)
  const undoRemove = useUndoRemove(mutate, onRemoved)
  const moves = useMoves(say)
  const root = useRef(null)
  // put the focus on a control once it has been drawn: { of: section id, on: 'head' | 'menu' } or 'add'
  const focusNext = useRef(null)
  useLayoutEffect(() => {
    if (!focusNext.current) return
    const { of, on } = focusNext.current
    const row = [...(root.current?.querySelectorAll('[data-section]') || [])].find((el) => el.dataset.section === of)
    const el = on === 'add' ? root.current?.querySelector('[data-add-section] [tabindex="0"]')
      : row?.querySelector(on === 'menu' ? '[aria-haspopup="menu"]' : '[aria-expanded]:not([aria-haspopup])')
    if (el) { focusNext.current = null; el.focus() }
  })

  const nameOf = (s) => s.label || 'Section without a name'
  const place = (id, to) => mutate((d) => moveSection(d, id, to))
  const named = (id) => nameOf(sections.find((s) => s.id === id) || {})
  const finishRename = (s, value, byKey) => {
    setRenaming(null)
    if (byKey) focusNext.current = { of: s.id, on: 'menu' }
    if (value === null || value.trim() === s.label) return
    mutate((d) => renameSection(d, s.id, value))
  }
  const toggleHidden = (s) => {
    mutate((d) => setHidden(d, s.id, !s.hidden))
    say(s.hidden ? `${nameOf(s)} is shown again.` : `${nameOf(s)} is hidden. ${hiddenNote}`)
  }
  const add = (title) => {
    const id = `custom:${newId()}`
    mutate((d) => addCustomSection(d, title, id))
    setAdding(false)
    if (!open.has(id)) onToggle(id)
    focusNext.current = { of: id, on: 'head' }
    say(`${title} added at the end.`)
  }
  const askDelete = (s) => {
    const n = (customSection(data, s.id)?.items || []).length
    askConfirm({
      title: `Delete “${nameOf(s)}”?`,
      body: `${n ? `The section and its ${n} item${n === 1 ? '' : 's'} are deleted.` : 'The section is deleted.'} To keep it and only leave it out, hide it instead.`,
      label: 'Delete section', danger: true,
      onConfirm: () => {
        askConfirm(null)
        if (open.has(s.id)) onToggle(s.id)
        mutate((d) => removeCustomSection(d, s.id))
        focusNext.current = { on: 'add' }
        say(`${nameOf(s)} deleted.`)
      },
    })
  }
  const reset = () => {
    const before = data.section_layout
    undoRemove('Section order reset', resetOrder, (d) => { if (before) d.section_layout = before; else delete d.section_layout })
    say('Sections are back in the usual order. Nothing in them changed.')
  }

  const editor = { data, setField, mutate, baseData, emptyNote, pageHint, onError, onRemoved }
  return (
    <AnnounceContext.Provider value={say}>
      <div ref={root} style={{ display: 'flex', flexDirection: 'column' }}>
        <div role="status"><VisuallyHidden>{said}</VisuallyHidden></div>
        <SectionShell name="Header" open={open.has('Header')} onToggle={() => onToggle('Header')}>
          <SectionEditor name="Header" {...editor} />
        </SectionShell>

        <DragDropContext
          dragHandleUsageInstructions={DRAG_HELP}
          onDragStart={(s, { announce }) => announce(`${named(s.draggableId)} picked up, position ${s.source.index + 1} of ${sections.length}.`)}
          onDragUpdate={(s, { announce }) => announce(s.destination ? `${named(s.draggableId)} at position ${s.destination.index + 1} of ${sections.length}.` : 'Outside the list. Dropped here, it goes back.')}
          onDragEnd={(s, { announce }) => {
            const to = s.destination?.index
            if (to === undefined || to === s.source.index) { announce(`${named(s.draggableId)} was not moved.`); return }
            place(s.draggableId, to)
            announce(`${named(s.draggableId)} moved to position ${to + 1} of ${sections.length}.`)
          }}>
          <Droppable droppableId="sections">
            {(drop) => (
              // spacing by margin, not gap: the drag library measures margins to open the slot
              <div ref={(el) => { drop.innerRef(el); moves.box.current = el }} {...drop.droppableProps}>
                {sections.map((s, i) => {
                  const custom = s.kind === 'custom'
                  const key = custom ? s.id : s.name
                  const name = nameOf(s)
                  return (
                    <Draggable key={s.id} draggableId={s.id} index={i}>
                      {(drag) => (
                        <div ref={drag.innerRef} {...drag.draggableProps} data-section={s.id} style={{ marginTop: 10, ...drag.draggableProps.style }}>
                          <SectionShell name={name} open={open.has(key)} onToggle={() => onToggle(key)}
                            count={custom ? (customSection(data, s.id)?.items || []).length : counts[s.name]}
                            meta={<>
                              {s.hidden && <Tag title={hiddenNote}>hidden</Tag>}
                              {changed?.[s.id] && <span title={`This section: ${changed[s.id]}`} style={{ flex: '0 100 auto', marginLeft: 'auto', minWidth: 0, fontSize: 10, color: 'var(--warn)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>● {changed[s.id]}</span>}
                            </>}
                            lead={(
                              <span {...drag.dragHandleProps} aria-label={`Drag ${name} to another place`} title="Drag to another place" className="v2-tight"
                                style={{ flex: '0 0 auto', display: 'flex', alignItems: 'center', alignSelf: 'stretch', padding: '0 4px 0 8px', color: 'var(--helper-ink)', cursor: 'grab' }}>
                                <GripGlyph />
                              </span>
                            )}
                            controls={(
                              <div style={{ flex: '0 0 auto', position: 'relative', display: 'flex', alignItems: 'center', gap: 5, paddingRight: 8 }}>
                                {moves.arrows({ id: 'section', i, n: sections.length, label: name, onMove: (to) => place(s.id, to), style: { fontSize: 9 } })}
                                <Button size="xs" variant="ghost" className="v2-tight" ariaLabel={`${s.hidden ? 'Show' : 'Hide'} ${name}`} title={s.hidden ? 'Show this section again' : hiddenNote}
                                  onClick={() => toggleHidden(s)} style={{ minWidth: 0, width: 38, height: 22, padding: 0 }}>{s.hidden ? 'Show' : 'Hide'}</Button>
                                <IconButton title={`More for ${name}`} ariaHaspopup="menu" ariaExpanded={menu === s.id} onClick={() => setMenu(menu === s.id ? null : s.id)}>⋯</IconButton>
                                {menu === s.id && (
                                  <SectionMenu name={name} onClose={() => setMenu(null)}
                                    onRename={() => { setMenu(null); setRenaming(s.id) }}
                                    usual={!custom && s.customLabel ? s.name : null}
                                    onUsual={() => { setMenu(null); mutate((d) => renameSection(d, s.id, '')) }}
                                    onDelete={custom ? () => { setMenu(null); askDelete(s) } : null} />
                                )}
                              </div>
                            )}
                            below={renaming === s.id && <RenameRow section={s} onDone={(v, byKey) => finishRename(s, v, byKey)} />}>
                            {custom
                              ? <CustomSectionEditor section={customSection(data, s.id)} name={name} mutate={mutate} onRemoved={onRemoved} />
                              : <SectionEditor name={s.name} {...editor} />}
                          </SectionShell>
                        </div>
                      )}
                    </Draggable>
                  )
                })}
                {drop.placeholder}
              </div>
            )}
          </Droppable>
        </DragDropContext>

        <div data-add-section style={{ marginTop: 10 }}>
          {adding ? <AddSection onAdd={add} onCancel={() => { setAdding(false); focusNext.current = { on: 'add' } }} />
            : <DashedAdd big disabled={sections.filter((s) => s.kind === 'custom').length >= MAX_CUSTOM_SECTIONS} onClick={() => setAdding(true)}>+ Add section</DashedAdd>}
        </div>
        {(sections.some((s) => s.hidden) || isReordered(data)) && (
          <div style={{ display: 'flex', alignItems: 'baseline', gap: 12, flexWrap: 'wrap', padding: '9px 2px 0' }}>
            <Helper style={{ flex: '1 1 200px', minWidth: 0, textWrap: 'pretty' }}>{sections.some((s) => s.hidden) ? hiddenNote : ''}</Helper>
            {isReordered(data) && <Link className="v2-tight" onClick={reset} title="Puts the sections back in the usual order. Nothing in them changes.">Reset order</Link>}
          </div>
        )}
        {children}
      </div>
    </AnnounceContext.Provider>
  )
}

function SectionMenu({ name, usual, onClose, onRename, onUsual, onDelete }) {
  useEscape(onClose)
  return (
    <Menu ariaLabel={`Actions for ${name}`} onDismiss={onClose} style={{ position: 'absolute', top: '100%', right: 8, marginTop: 5, zIndex: 45, width: 210 }}>
      <MenuItem icon="✎" onClick={onRename}>Rename…</MenuItem>
      {usual && <MenuItem icon="↩" onClick={onUsual}>Name it “{usual}” again</MenuItem>}
      {onDelete && <MenuItem danger icon="✕" onClick={onDelete}>Delete section…</MenuItem>}
    </Menu>
  )
}

// Enter or leaving the field saves, Escape does not. `done` stops the blur that follows either.
function RenameRow({ section, onDone }) {
  const done = useRef(false)
  const finish = (value, byKey) => { if (!done.current) { done.current = true; onDone(value, byKey) } }
  const builtin = section.kind === 'builtin'
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 4, padding: '0 14px 12px' }}>
      <Label>Section name</Label>
      <Input autoFocus defaultValue={section.label} maxLength={MAX_LABEL} ariaLabel={`Name of the section ${section.label}`} onFocus={(e) => e.target.select()}
        onBlur={(e) => finish(e.target.value, false)}
        onKeyDown={(e) => {
          if (e.key === 'Enter') { e.preventDefault(); finish(e.currentTarget.value, true) }
          // marked handled, so that nothing else on the screen closes with it
          else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); finish(null, true) }
        }} />
      <Helper size="xs">Printed as the heading. Enter saves, Escape cancels.{builtin ? ` Left empty, it is “${section.name}” again.` : ''}</Helper>
      {section.id === 'summary' && <Helper size="xs">Some templates and the Word file print no heading over a summary that comes first. A name you give it here is printed everywhere.</Helper>}
    </div>
  )
}

function AddSection({ onAdd, onCancel }) {
  const [name, setName] = useState('')
  const ready = !!name.trim()
  return (
    <Card style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
      <Label>Name of the new section</Label>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <Input autoFocus value={name} onChange={setName} maxLength={MAX_LABEL} placeholder="Certifications" ariaLabel="Name of the new section" style={{ flex: '1 1 150px', width: 'auto' }}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && ready) { e.preventDefault(); onAdd(name.trim()) }
            else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); onCancel() }
          }} />
        <Button size="sm" disabled={!ready} onClick={() => onAdd(name.trim())}>Add</Button>
        <Button size="sm" variant="secondary" onClick={onCancel}>Cancel</Button>
      </div>
    </Card>
  )
}

const ITEM_NAMES = { text: 'Text', bullets: 'Bullet list', entry: 'Entry' }

// A section the user added: a list of texts, bullet lists and entries, in any order.
export function CustomSectionEditor({ section, name, mutate, onRemoved }) {
  const items = Array.isArray(section?.items) ? section.items : []
  const undoRemove = useUndoRemove(mutate, onRemoved)
  const moves = useMoves()
  const at = (d) => customSection(d, section.id)
  const set = (i, field) => (v) => mutate((d) => { at(d).items[i][field] = v })
  const full = items.length >= MAX_ITEMS
  const added = useRef(false)
  useEffect(() => {   // write in a new item straight away
    if (!added.current) return
    added.current = false
    const cards = moves.box.current?.querySelectorAll('[data-item]')
    cards?.[cards.length - 1]?.querySelector('textarea, input')?.focus()
  }, [items.length, moves.box])
  const addItem = (type) => () => { added.current = true; mutate((d) => { const s = at(d); s.items = [...(Array.isArray(s.items) ? s.items : []), newItem(type)] }) }
  return (
    <div ref={moves.box} style={{ display: 'flex', flexDirection: 'column', gap: 9, paddingTop: 10 }}>
      {items.map((it, i) => {
        const what = ITEM_NAMES[it?.type]
        if (!what) return null   // written by a newer release: kept, and not shown
        const label = it.type === 'entry' && it.title ? it.title : `${what.toLowerCase()} ${i + 1}`
        return (
          <Card key={it.id || i} style={{ padding: 11 }}>
            <div data-item style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {it.type === 'text' && <Field label="Text" multiline rows={3} value={it.text} onChange={set(i, 'text')} />}
              {it.type === 'bullets' && <Label>Bullet list</Label>}
              {it.type === 'entry' && (
                <>
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 7 }}>
                    <MicroField label="Title" value={it.title} onChange={set(i, 'title')} />
                    <MicroField label="Subtitle" value={it.subtitle} onChange={set(i, 'subtitle')} placeholder="Issuer, employer, client…" />
                    <MicroField label="Date" value={it.date} onChange={set(i, 'date')} />
                    <MicroField label="Location" value={it.location} onChange={set(i, 'location')} />
                  </div>
                  <MicroField label="Description" value={it.description} onChange={set(i, 'description')} />
                </>
              )}
              {it.type !== 'text' && (
                <BulletRows bullets={it.bullets} at={(d) => at(d)?.items?.find((x) => x?.id === it.id)} of={label} listId={`${section.id}-${it.id}`} mutate={mutate} onRemoved={onRemoved} />
              )}
              <EntryFoot arrows={items.length > 1 && moves.arrows({ id: 'item', i, n: items.length, label: `${label} in ${name}`, onMove: (to) => mutate((d) => moveItem(at(d).items, i, to)) })}>
                <RemoveLink onClick={() => undoRemove(`Removed ${what.toLowerCase()}`,
                  (d) => at(d).items.splice(i, 1),
                  (d) => { const s = at(d); if (s) (s.items = s.items || []).splice(i, 0, it) })}>Remove {what.toLowerCase()}</RemoveLink>
              </EntryFoot>
            </div>
          </Card>
        )
      })}
      {items.length === 0 && <Helper>Nothing in it yet. An empty section is not printed.</Helper>}
      <div style={{ display: 'flex', gap: 7, flexWrap: 'wrap' }}>
        {['entry', 'bullets', 'text'].map((t) => (
          <DashedAdd key={t} disabled={full} onClick={addItem(t)} style={{ flex: '1 1 90px', padding: '0 8px' }}>+ {ITEM_NAMES[t]}</DashedAdd>
        ))}
      </div>
    </div>
  )
}
