// The Feed's filter menus: the dropdown shell, the facts behind "More", and the saved views.
// What a filter means and what is sent lives in feedFilters.js; the views' storage in savedViews.js.
import React, { useLayoutEffect, useRef, useState } from 'react'
import { Button, Check as UICheck, Helper, IconButton, Input, Label, Link, Menu, MenuItem, Pill, Radio, Rule } from '../ui'
import { useAccounts } from '../accounts'
import { CLEARANCE, EMPLOYMENT } from '../jobFacts'
import { MORE_KEYS, FILTER_DEFAULTS, POSTED_BANDS, REPEATS, moreCount } from '../feedFilters'
import { EXAMPLES, MAX_NAME, MAX_VIEWS, isCurrent, nameProblem } from '../savedViews'

// small dropdown shell (trigger pill + panel + backdrop). Flips to right-align
// when the panel would overflow the viewport's right edge.
//
// `inset` wraps field-row popups (Score, Salary) in the same 11px gutter list-menu items get from MenuItem's padding,
// so all popups share one inner content edge (17px in from the panel border). `tall` lets the panel
// take the height that is left in the window instead of 360.
export function Drop({ label, active, open, onToggle, children, width = 216, trigger, onClear, inset, tall, menuRole, menuLabel }) {
  const ref = useRef(null)
  const [pos, setPos] = useState(null)
  useLayoutEffect(() => {
    if (!open || !ref.current) { setPos(null); return }
    const r = ref.current.getBoundingClientRect()
    // fixed positioning escapes the list/detail clip; flip left when it would
    // overflow the right edge, and keep it on-screen
    const left = (r.left + width > window.innerWidth - 12) ? Math.max(8, r.right - width) : r.left
    setPos({ left, top: r.bottom + 5, maxHeight: tall ? Math.min(620, window.innerHeight - r.bottom - 17) : 360 })
  }, [open, width, tall])
  return (
    <div ref={ref} data-drop style={{ position: 'relative', flex: '0 0 auto' }}>
      {trigger ? trigger(onToggle) : (
        <Pill on={active} onClick={onToggle} ariaExpanded={open} ariaHaspopup="menu">
          {label}
          {active && onClear
            ? <span onClick={(e) => { e.stopPropagation(); onClear() }} title="Clear" style={{ fontSize: 11, opacity: 0.7 }}>✕</span>
            : <span style={{ fontSize: 10, opacity: 0.6 }}>▾</span>}
        </Pill>
      )}
      {open && pos && (
        <>
          <div onClick={onToggle} style={{ position: 'fixed', inset: 0, zIndex: 44 }} />
          <Menu role={menuRole} ariaLabel={menuLabel} className="v2-scroll" style={{ position: 'fixed', left: pos.left, top: pos.top, zIndex: 45, width, maxHeight: pos.maxHeight, overflowY: 'auto', overflowX: 'hidden', boxSizing: 'border-box' }}>
            {inset ? <div style={{ padding: '6px 11px' }}>{children}</div> : children}
          </Menu>
        </>
      )}
    </div>
  )
}

export function Check({ on, label, count, onClick, radio, title }) {
  return (
    <MenuItem ellipsis onClick={onClick} hint={count} hintMono role={radio ? 'menuitemradio' : 'menuitemcheckbox'} ariaChecked={!!on} title={title}
      icon={radio ? <Radio checked={on} /> : <UICheck checked={on} />}>
      {label}
    </MenuItem>
  )
}

const Group = ({ title, children, note }) => (
  <div role="group" aria-label={title} style={{ display: 'flex', flexDirection: 'column', gap: 1, minWidth: 0 }}>
    <Label style={{ padding: '6px 11px 3px' }}>{title}</Label>
    {children}
    {note && <Helper size="xs" style={{ padding: '4px 11px 2px' }}>{note}</Helper>}
  </div>
)

// Several filters most lists do not need every day, in one panel. `counts` are the facet counts by name.
export function MoreFilters({ filters, counts, searches, onChange, onToggleValue }) {
  const { employment_type: types, clearance, posted_within: days, posted_unknown: keepUndated, found_by: found, repeats } = filters
  // a level nobody asks for is only in the way, unless it is picked
  const levels = CLEARANCE.filter(([k]) => (counts.clearance[k] ?? 0) > 0 || clearance.includes(k))
  const listed = new Set(searches.map((s) => s.id))
  const finders = [...searches, ...found.filter((id) => !listed.has(id)).map((id) => ({ id, name: 'A search deleted since', count: 0 }))]
  return (
    <>
      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 1fr)', gap: '0 6px' }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6, minWidth: 0 }}>
          <Group title="Employment type">
            {[...EMPLOYMENT, ['unknown', 'Not stated']].map(([k, label]) => (
              <Check key={k} on={types.includes(k)} label={label} count={counts.employment_type[k] ?? 0} onClick={() => onToggleValue('employment_type', k)} />
            ))}
          </Group>
          <Group title="Posted">
            {POSTED_BANDS.map(([k, label]) => (
              <Check radio key={k} on={days === k} label={label} count={counts.posted[k] ?? 0}
                onClick={() => onChange(days === k ? { posted_within: '' } : { posted_within: k })} />
            ))}
            <Check on={!!days && keepUndated} label="Keep jobs without a date" count={counts.posted.unknown ?? 0}
              onClick={() => onChange(days ? { posted_unknown: !keepUndated } : { posted_within: '7', posted_unknown: true })} />
          </Group>
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6, minWidth: 0 }}>
          <Group title="Clearance" note="Read from the posting's text">
            <Check on={clearance.includes('any')} label="Any clearance mentioned" count={counts.clearance.any ?? 0} onClick={() => onToggleValue('clearance', 'any')} />
            {levels.map(([k, label]) => (
              <Check key={k} on={clearance.includes(k)} label={label} count={counts.clearance[k] ?? 0} onClick={() => onToggleValue('clearance', k)} />
            ))}
            <Check on={clearance.includes('unknown')} label="Not mentioned" count={counts.clearance.unknown ?? 0} onClick={() => onToggleValue('clearance', 'unknown')} />
          </Group>
          <Group title="Found by" note="Counts every search that found the job, not only the first">
            {finders.map((s) => (
              <Check key={s.id} on={found.includes(s.id)} label={s.id === 'none' ? 'No search' : s.name || 'Unnamed search'} count={s.count}
                title={s.id === 'none' ? 'Company pages and jobs added by hand' : s.name}
                onClick={() => onToggleValue('found_by', s.id)} />
            ))}
          </Group>
          <Group title="Possible repeats" note="The same text as another job, under another number or place">
            {REPEATS.map(([k, label]) => (
              <Check radio key={k} on={repeats === k} label={label} count={k === 'only' ? counts.repeats : undefined}
                onClick={() => onChange({ repeats: repeats === k ? '' : k })} />
            ))}
          </Group>
        </div>
      </div>
      {moreCount(filters) > 0 && (
        <div style={{ padding: '6px 11px 4px', borderTop: '1px solid var(--line-soft)', marginTop: 4 }}>
          <Link onClick={() => onChange({ ...Object.fromEntries(MORE_KEYS.map((k) => [k, FILTER_DEFAULTS[k]])), posted_unknown: false })}>Clear these filters</Link>
        </div>
      )}
    </>
  )
}

// What the filters leave out only because a job does not say, each with a way back in. The box is
// always mounted, so a screen reader hears the line when a filter makes it appear.
export function HiddenUnknowns({ items, onShow }) {
  return (
    <div role="status" data-hidden-unknowns style={items.length ? { padding: '0 14px 8px 24px', display: 'flex', flexDirection: 'column', gap: 2 } : undefined}>
      {items.map((h) => (
        <Helper key={h.key} style={{ textWrap: 'pretty' }}>
          Hidden: {h.text}.{' '}
          <Link onClick={() => onShow(h.patch)} ariaLabel={`Show ${h.text}`}>Show them</Link>
        </Helper>
      ))}
    </div>
  )
}

// Save, apply, rename and delete. `state` is what is on screen now: { filters, sort, title }.
export function ViewsMenu({ views, state, onApply, onSave, onRename, onDelete }) {
  const { multi } = useAccounts()
  const [name, setName] = useState('')
  const [tried, setTried] = useState(false)
  const [editing, setEditing] = useState(null)   // { id, name }
  const box = useRef(null)
  const problem = nameProblem(views, name)
  const full = views.length >= MAX_VIEWS
  const save = () => {
    setTried(true)
    if (problem || full) return
    onSave(name.trim()); setName(''); setTried(false)
  }
  const renameProblem = editing ? nameProblem(views, editing.name, editing.id) : ''
  const endRename = (keep) => {
    if (keep && renameProblem) return
    if (keep) onRename(editing.id, editing.name)
    const { id } = editing
    setEditing(null)
    // the field is gone: put the keyboard back on the button that opened it
    requestAnimationFrame(() => box.current?.querySelector(`[data-rename="${CSS.escape(id)}"] [tabindex]`)?.focus())
  }
  const spare = EXAMPLES.filter((e) => !views.some((v) => v.name.toLowerCase() === e.name.toLowerCase()))
  return (
    <div ref={box} style={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
      <Label style={{ padding: '6px 11px 3px' }}>Saved views</Label>
      {!views.length && <Helper style={{ padding: '2px 11px 6px' }}>None yet. Set the filters you want, then save them here.</Helper>}
      {views.map((v) => (editing?.id === v.id ? (
        <div key={v.id} style={{ display: 'flex', flexDirection: 'column', gap: 4, padding: '4px 11px' }}>
          <div style={{ display: 'flex', gap: 6 }}>
            <Input autoFocus value={editing.name} maxLength={MAX_NAME} invalid={!!renameProblem} ariaLabel={`New name for ${v.name}`} style={{ flex: 1, minWidth: 0 }}
              onChange={(x) => setEditing({ id: v.id, name: x })}
              onKeyDown={(e) => {
                if (e.key === 'Enter') { e.preventDefault(); endRename(true) }
                if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); endRename(false) }   // cancels the rename, not the menu
              }} />
            <Button size="sm" onClick={() => endRename(true)} disabled={!!renameProblem}>Rename</Button>
          </div>
          {renameProblem && <Helper size="xs" style={{ color: 'var(--bad)' }}>{renameProblem}</Helper>}
        </div>
      ) : (
        <div key={v.id} style={{ display: 'flex', alignItems: 'center', gap: 2 }}>
          <MenuItem ellipsis selected={isCurrent(v, state)} hint={isCurrent(v, state) ? '✓' : null} title={v.name} onClick={() => onApply(v)} style={{ flex: 1, minWidth: 0 }}>{v.name}</MenuItem>
          <span data-rename={v.id}><IconButton title="Rename" ariaLabel={`Rename ${v.name}`} onClick={() => setEditing({ id: v.id, name: v.name })}>✎</IconButton></span>
          <IconButton title="Delete" ariaLabel={`Delete ${v.name}`} onClick={() => onDelete(v)}>✕</IconButton>
        </div>
      )))}
      <Rule style={{ margin: '6px 0' }} />
      <div style={{ padding: '2px 11px 6px', display: 'flex', flexDirection: 'column', gap: 5 }}>
        <Label>Save the current filters</Label>
        <div style={{ display: 'flex', gap: 6 }}>
          <Input value={name} onChange={setName} maxLength={MAX_NAME} placeholder="Name this view" ariaLabel="Name for the new view" invalid={tried && !!problem} style={{ flex: 1, minWidth: 0 }}
            onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); save() } }} />
          <Button size="sm" onClick={save} disabled={full}>Save view</Button>
        </div>
        <Helper size="xs" style={tried && problem ? { color: 'var(--bad)' } : undefined}>
          {full ? `${MAX_VIEWS} views is the most. Delete one to save another.`
            : tried && problem ? problem
              : `Keeps filters, sort order and title search in this browser${multi ? ' until you switch accounts' : ''}.`}
        </Helper>
      </div>
      {spare.length > 0 && (
        <>
          <Rule style={{ margin: '4px 0' }} />
          <Label style={{ padding: '6px 11px 3px' }}>Examples</Label>
          {spare.map((e) => (
            <MenuItem key={e.id} onClick={() => onApply(e)} style={{ alignItems: 'flex-start' }}>
              <span style={{ display: 'flex', flexDirection: 'column', gap: 1 }}><span>{e.name}</span><Helper size="xs">{e.hint}</Helper></span>
            </MenuItem>
          ))}
        </>
      )}
    </div>
  )
}
