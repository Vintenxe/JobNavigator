// Settings › Configuration: all searches and key settings on one page (to read or print), the same
// as a file to keep, and a file read back with a preview before anything changes.
import React, { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import api from '../api'
import { downloadErrorReason, saveBlob } from '../download'
import { Button, Card, Check, FooterRow, Heading, HeaderRow, Helper, IconButton, Label, Link, ModalPanel, Notice, Tag, VisuallyHidden } from '../ui'
import { errorText } from './SettingsAccounts'
import { fieldLabel, searchRows, settingLabel, settingRows, shownValue } from './configLabels'
import '../theme.css'

const count = (n, one, many = `${one}${/(ch|s|x)$/.test(one) ? 'es' : 's'}`) => `${n} ${n === 1 ? one : many}`

// Blob.text() with the FileReader way for engines without it.
const readFile = (file) => (typeof file.text === 'function' ? file.text() : new Promise((resolve, reject) => {
  const r = new FileReader()
  r.onload = () => resolve(String(r.result || ''))
  r.onerror = () => reject(r.error)
  r.readAsText(file)
}))

// One line of the section: what it does on the left, its control on the right; stacks when narrow.
function Line({ label, help, children }) {
  return (
    // ui: keep — a settings row like Settings.jsx's own: its bottom rule is the list's divider
    <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '10px 24px', minHeight: 52, padding: '9px 0', borderBottom: '1px solid var(--line-soft)' }}>
      <div style={{ flex: '0 1 356px', minWidth: 210, display: 'flex', flexDirection: 'column', gap: 2 }}>
        <span style={{ fontSize: 13, lineHeight: '18px', fontWeight: 500 }}>{label}</span>
        <Helper style={{ textWrap: 'pretty' }}>{help}</Helper>
      </div>
      <div style={{ flex: '1 1 260px', minWidth: 0, display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 14 }}>{children}</div>
    </div>
  )
}

export default function ConfigPanel({ push, onChanged }) {
  const [prompts, setPrompts] = useState(false)
  const [busy, setBusy] = useState('')                 // 'export' | 'read' | 'summary'
  const [problem, setProblem] = useState('')           // why the chosen file was not taken; stays on the row
  const [plan, setPlan] = useState(null)               // { file, document, preview }
  const [doc, setDoc] = useState(null)                 // the export, for the summary
  const input = useRef(null)
  const openSummaryBox = useRef(null), importBox = useRef(null)
  // A closed dialog gives the keyboard back to the button that opened it.
  const back = (box) => setTimeout(() => box.current?.querySelector('button')?.focus(), 0)
  const run = async (what, fn, fallback) => {
    if (busy) return
    setBusy(what)
    try { await fn() } catch (e) {
      console.error(e)
      push({ kind: 'error', msg: (await downloadErrorReason(e)) || errorText(e, fallback) })
    } finally { setBusy('') }
  }
  const download = () => run('export', async () => {
    saveBlob(await api.get('/config/export', { params: { include_prompts: prompts }, responseType: 'blob' }), 'jobnavigator-config.json')
    push({ kind: 'success', msg: 'Configuration downloaded' })
  }, 'Could not download the configuration. Try again.')
  const openSummary = () => run('summary', async () => {
    setDoc((await api.get('/config/export')).data)
  }, 'Could not load the configuration. Try again.')
  const choose = async (file) => {
    if (!file) return
    setProblem(''); setBusy('read')
    try {
      let document
      try { document = JSON.parse(await readFile(file)) } catch { setProblem(`${file.name} is not a configuration file. Choose the .json file that Download made.`); return }
      const { data } = await api.post('/config/import', { document })
      setPlan({ file: file.name, document, preview: data })
    } catch (e) {
      console.error(e)
      setProblem(errorText(e, 'Could not read the file. Try again.'))
    } finally {
      setBusy('')
      if (input.current) input.current.value = ''      // the same file can be chosen again
    }
  }
  const imported = (out) => {
    setPlan(null); back(importBox)
    const parts = [out.created.length && `${count(out.created.length, 'search')} added, paused`,
      out.updated.length && `${count(out.updated.length, 'setting')} changed`].filter(Boolean)
    push({ kind: 'success', msg: parts.length ? `${parts.join('. ')}.` : 'Everything you picked was already here. Nothing changed.' })
    ;(out.warnings || []).forEach((msg) => push({ kind: 'error', msg }))
    window.dispatchEvent(new CustomEvent('jn:counts-changed'))
    onChanged?.()
  }
  return (
    <>
      <Line label="Summary" help="All searches and the main settings on one page, to read or print.">
        <span ref={openSummaryBox}><Button as="button" variant="secondary" size="sm" busy={busy === 'summary'} ariaHaspopup="dialog" onClick={openSummary}>Open summary</Button></span>
      </Line>
      <Line label="Download" help="Searches with their terms and schedules, filters, scoring options and timings, as a file. It never holds passwords, API keys, sign-ins, email addresses or your résumés.">
        <Button as="button" variant="secondary" size="sm" busy={busy === 'export'} onClick={download}>↓ Download file</Button>
        <Check checked={prompts} onChange={setPrompts} label="Include my prompts (they can hold personal text)" />
      </Line>
      <Line label="Import" help="Choose a downloaded file. You see what would change and pick what to take. Nothing changes before that.">
        <input ref={input} type="file" accept=".json,application/json" hidden data-config-file onChange={(e) => choose(e.target.files?.[0])} />
        <span ref={importBox}><Button as="button" variant="secondary" size="sm" busy={busy === 'read'} onClick={() => input.current?.click()}>Choose file…</Button></span>
        <span role="status" style={{ minWidth: 0 }}>{problem && <Helper style={{ color: 'var(--bad)' }}>{problem}</Helper>}</span>
      </Line>
      {plan && <ImportModal plan={plan} onClose={() => { setPlan(null); back(importBox) }} onImported={imported} />}
      {doc && <SummaryModal doc={doc} onClose={() => { setDoc(null); back(openSummaryBox) }} />}
    </>
  )
}

// ── import ───────────────────────────────────────────────────────────────────
const SEARCH_STATE = {
  added: ['New', 'good'], changed: ['Different', 'warn'], same: ['Already here', 'neutral'], invalid: ['Cannot be used', 'bad'],
}
const SETTING_STATE = { changed: ['Different', 'warn'], same: ['Already so', 'neutral'], invalid: ['Cannot be used', 'bad'] }

function Change({ label, from, to }) {
  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0 8px', fontSize: 12, lineHeight: '18px', color: 'var(--text-2)' }}>
      {label && <span style={{ flex: '0 0 auto', color: 'var(--muted)' }}>{label}:</span>}
      <span style={{ minWidth: 0, overflowWrap: 'anywhere' }}><VisuallyHidden>now </VisuallyHidden>{from}</span>
      <span aria-hidden="true">→</span>
      <span style={{ minWidth: 0, overflowWrap: 'anywhere', color: 'var(--text)', fontWeight: 500 }}><VisuallyHidden>in the file </VisuallyHidden>{to}</span>
    </div>
  )
}

function Entry({ name, state, checked, onPick, children }) {
  const [word, tone] = state
  return (
    <Card style={{ padding: '10px 12px', display: 'flex', flexDirection: 'column', gap: 5, background: 'var(--bg)' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0 }}>
        {onPick
          ? <Check checked={checked} onChange={onPick} label={name} ariaLabel={`Import ${name}`} style={{ flex: 1, fontWeight: 500 }} />
          : <span style={{ flex: 1, minWidth: 0, fontSize: 12, fontWeight: 500, color: 'var(--text-2)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{name}</span>}
        <Tag tone={tone}>{word}</Tag>
      </div>
      {children}
    </Card>
  )
}

function Group({ title, note, open, all, onAll, children }) {
  return (
    <section aria-label={title} style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 12 }}>
        <Label>{title}</Label>
        {open > 0 && <Link onClick={onAll} ariaLabel={`${all ? 'Clear' : 'Select'} all: ${title}`} style={{ marginLeft: 'auto' }}>{all ? 'Clear all' : 'Select all'}</Link>}
      </div>
      <Helper>{note}</Helper>
      {children}
    </section>
  )
}

export function ImportModal({ plan, onClose, onImported }) {
  const { preview } = plan
  const [picked, setPicked] = useState(() => new Set())          // search indexes
  const [keys, setKeys] = useState(() => new Set())              // setting keys
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const canSearch = preview.searches.filter((s) => s.status === 'added' || s.status === 'changed').map((s) => s.index)
  const canSet = preview.settings.filter((s) => s.status === 'changed' && s.editable).map((s) => s.key)
  const flip = (set, id) => set((cur) => { const n = new Set(cur); if (!n.delete(id)) n.add(id); return n })
  const flipAll = (set, cur, ids) => set(cur.size === ids.length ? new Set() : new Set(ids))
  const same = preview.settings.filter((s) => s.status === 'same').length
  const total = picked.size + keys.size
  const chosen = [picked.size && count(picked.size, 'search'), keys.size && count(keys.size, 'setting')].filter(Boolean).join(' and ')
  const apply = async () => {
    if (!total || busy) return
    setBusy(true); setError('')
    try {
      const { data } = await api.post('/config/import', { document: plan.document, dry_run: false, apply: { searches: [...picked], settings: [...keys] } })
      onImported(data)
    } catch (e) {
      console.error(e)
      setError(errorText(e, 'The server did not answer.')); setBusy(false)
    }
  }
  return (
    <ModalPanel width={720} title="Import a configuration" onClose={onClose} trapFocus style={{ maxWidth: 'calc(100vw - 48px)', maxHeight: 'calc(100vh - 64px)', overflow: 'hidden' }}>
      <HeaderRow variant="compact" align="center" style={{ gap: 10 }}>
        <Heading className="v2-dialogtitle">Import a configuration</Heading>
        <Helper style={{ minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{plan.file}</Helper>
        <IconButton onClick={onClose} title="Close" style={{ marginLeft: 'auto' }}>✕</IconButton>
      </HeaderRow>
      <div className="v2-scroll" style={{ flex: 1, minHeight: 0, overflow: 'auto', padding: '14px 22px 20px', display: 'flex', flexDirection: 'column', gap: 22 }}>
        <Group title={`Searches · ${preview.searches.length}`} open={canSearch.length} all={picked.size === canSearch.length} onAll={() => flipAll(setPicked, picked, canSearch)}
          note={preview.searches.length ? 'Added next to yours and paused, so nothing runs until you resume it. Your own searches are never changed.' : 'The file holds no searches.'}>
          {preview.searches.map((s) => (
            <Entry key={s.index} name={s.name} state={SEARCH_STATE[s.status]} checked={picked.has(s.index)}
              onPick={canSearch.includes(s.index) ? () => flip(setPicked, s.index) : undefined}>
              {s.status !== 'invalid' && s.new_name && s.new_name !== s.name && <Helper>You have a search with this name. This one is added as “{s.new_name}”.</Helper>}
              {s.status === 'added' && <Helper style={{ overflowWrap: 'anywhere' }}>{searchRows(s.values).slice(0, 8).map(([k, v]) => `${k}: ${v}`).join(' · ')}</Helper>}
              {s.status === 'changed' && s.changes.map((c) => <Change key={c.field} label={fieldLabel(c.field)} from={shownValue(c.field, c.old)} to={shownValue(c.field, c.new)} />)}
              {s.warnings.map((w) => <Helper key={w} style={{ color: 'var(--warn)' }}>{w}</Helper>)}
              {s.errors.map((w) => <Helper key={w} style={{ color: 'var(--bad)' }}>{w}</Helper>)}
            </Entry>
          ))}
        </Group>
        <Group title={`Settings · ${preview.settings.length}`} open={canSet.length} all={keys.size === canSet.length} onAll={() => flipAll(setKeys, keys, canSet)}
          note={!preview.settings.length ? 'The file holds no settings.'
            : canSet.length ? `Each one you select replaces your value.${same ? ` ${count(same, 'setting is', 'settings are')} the same already and not listed.` : ''}`
              : 'No setting to change: they are the same already, or cannot be used here.'}>
          {preview.settings.filter((s) => s.status !== 'same').map((s, i) => (
            <Entry key={`${s.key}-${i}`} name={settingLabel(s.key)} state={SETTING_STATE[s.status]} checked={keys.has(s.key)}
              onPick={canSet.includes(s.key) && s.status === 'changed' ? () => flip(setKeys, s.key) : undefined}>
              {s.status === 'changed' && <Change from={shownValue(s.key, s.old)} to={shownValue(s.key, s.new)} />}
              {s.error && <Helper style={{ color: s.status === 'invalid' ? 'var(--bad)' : 'var(--muted)' }}>{s.error}</Helper>}
            </Entry>
          ))}
        </Group>
      </div>
      {error && <Notice tone="bad" style={{ margin: '0 22px 12px' }}><span role="alert" style={{ fontSize: 12.5, lineHeight: '18px' }}>{error} Nothing was imported.</span></Notice>}
      <FooterRow variant="compact" bg="page">
        <span role="status"><Helper>{total ? `${chosen} selected` : 'Nothing selected yet'}</Helper></span>
        <Button as="button" variant="secondary" size="sm" onClick={onClose} style={{ marginLeft: 'auto' }}>Cancel</Button>
        <Button as="button" size="sm" disabled={!total} busy={busy} onClick={apply}>{total ? `Import ${chosen}` : 'Import'}</Button>
      </FooterRow>
    </ModalPanel>
  )
}

// ── summary ──────────────────────────────────────────────────────────────────
const LONG = 240       // a list longer than this is cut on screen; the printed page has all of it
function Rows({ rows }) {
  const [open, setOpen] = useState(() => new Set())
  return (
    <dl style={{ margin: 0, display: 'grid', gridTemplateColumns: 'minmax(120px, 220px) minmax(0, 1fr)', gap: '4px 16px', fontSize: 12.5, lineHeight: '18px' }}>
      {rows.map(([label, value]) => {
        const cut = value.length > LONG && !open.has(label)
        return (
          <React.Fragment key={label}>
            <dt style={{ color: 'var(--muted)' }}>{label}</dt>
            <dd style={{ margin: 0, minWidth: 0, overflowWrap: 'anywhere', whiteSpace: 'pre-wrap', color: 'var(--text)' }}>
              {cut ? `${value.slice(0, LONG)}… ` : value}
              {cut && <Link onClick={() => setOpen((s) => new Set(s).add(label))} ariaLabel={`Show all of ${label}`}>Show all</Link>}
            </dd>
          </React.Fragment>
        )
      })}
    </dl>
  )
}

export function SummaryModal({ doc, onClose }) {
  const groups = settingRows(doc.settings)
  const active = doc.searches.filter((s) => s.active).length
  return (
    <ModalPanel width={860} title="Configuration summary" onClose={onClose} trapFocus style={{ maxWidth: 'calc(100vw - 48px)', maxHeight: 'calc(100vh - 64px)', overflow: 'hidden' }}>
      <HeaderRow variant="compact" align="center" style={{ gap: 10 }}>
        <Heading className="v2-dialogtitle">Configuration summary</Heading>
        <Helper>{count(doc.searches.length, 'search')}, {active} active</Helper>
        <Button as="button" variant="secondary" size="sm" onClick={() => window.print()} style={{ marginLeft: 'auto' }}>Print</Button>
        <IconButton onClick={onClose} title="Close">✕</IconButton>
      </HeaderRow>
      <div className="v2-scroll" tabIndex={0} role="region" aria-label="Configuration" style={{ flex: 1, minHeight: 0, overflow: 'auto', padding: '16px 22px 24px', display: 'flex', flexDirection: 'column', gap: 24 }}>
        <section style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <Label>Searches</Label>
          {!doc.searches.length && <Helper>No searches yet.</Helper>}
          {doc.searches.map((s, i) => (
            <Card key={i} style={{ padding: '12px 14px', display: 'flex', flexDirection: 'column', gap: 8, background: 'var(--bg)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <Heading strong size={15} style={{ minWidth: 0, overflowWrap: 'anywhere' }}>{s.name}</Heading>
                <Tag tone={s.active ? 'good' : 'neutral'}>{s.active ? 'Active' : 'Paused'}</Tag>
              </div>
              <Rows rows={searchRows(s)} />
            </Card>
          ))}
        </section>
        {groups.map(([title, rows]) => (
          <section key={title} style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            <Label>{title}</Label>
            <Rows rows={rows} />
          </section>
        ))}
      </div>
      <PrintPage doc={doc} groups={groups} />
    </ModalPanel>
  )
}

// What the printer gets instead of the app: plain black text, one column (theme.css .jn-print).
function PrintPage({ doc, groups }) {
  const [host] = useState(() => document.createElement('div'))
  useEffect(() => {
    host.className = 'jn-print'
    document.body.appendChild(host)
    return () => host.remove()
  }, [host])
  const table = (rows) => <table><tbody>{rows.map(([k, v]) => <tr key={k}><th scope="row">{k}</th><td>{v}</td></tr>)}</tbody></table>
  return createPortal(
    <>
      <h1>JobNavigator configuration</h1>
      <p>{new Date(doc.exported_at).toLocaleString()}</p>
      <h2>Searches</h2>
      {doc.searches.map((s, i) => <section key={i}><h3>{s.name} ({s.active ? 'active' : 'paused'})</h3>{table(searchRows(s))}</section>)}
      {groups.map(([title, rows]) => <section key={title}><h2>{title}</h2>{table(rows)}</section>)}
    </>, host)
}
