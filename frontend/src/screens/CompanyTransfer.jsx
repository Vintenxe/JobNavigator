// Import / export of the tracked companies as one file (backend/company_transfer.py). The import
// shows what each entry would do before anything is added; added companies start inactive.
import React, { useRef, useState } from 'react'
import api from '../api'
import { Button, FooterRow, HeaderRow, Heading, Helper, Menu, MenuItem, ModalPanel, TableRow, Tag } from '../ui'

const MAX_BYTES = 5 * 1024 * 1024
const ACTIONS = { add: ['Will be added', 'good'], skip: ['Skipped', 'neutral'], invalid: ['Not usable', 'bad'] }
const plural = (n, one = 'company', many = 'companies') => `${n} ${n === 1 ? one : many}`

const errMsg = (e, fallback) => {
  const d = e?.response?.data
  return (typeof d?.message === 'string' && d.message) || (typeof d?.detail === 'string' && d.detail) || fallback
}

function save(document) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(document, null, 1)], { type: 'application/json' }))
  const a = window.document.createElement('a')
  a.href = url
  a.download = `jobnavigator-companies-${new Date().toISOString().slice(0, 10)}.json`
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function PreviewModal({ file, onClose, onDone, pushToast }) {
  const [busy, setBusy] = useState(false)
  const { document, result } = file
  const { add, skip, invalid } = result.counts
  // what needs a look first; the skipped ones, often most of a list, last
  const rows = ['invalid', 'add', 'skip'].flatMap((a) => result.companies.filter((c) => c.action === a))
  const apply = async () => {
    if (busy) return
    setBusy(true)
    try {
      const { data } = await api.post('/companies/import', { document, dry_run: false })
      pushToast({ kind: 'success', msg: `${plural(data.created)} added, inactive. Activate the ones you want scraped` })
      onClose(); onDone()
    } catch (e) {
      console.error(e); pushToast({ kind: 'error', msg: errMsg(e, 'Could not import the companies. Nothing was added') })
      setBusy(false)
    }
  }
  return (
    <ModalPanel width={680} title="Import companies" onClose={onClose} zIndex={60} trapFocus style={{ maxWidth: '94vw', maxHeight: 'min(620px, 90vh)', overflow: 'hidden' }}>
      <HeaderRow align="stretch" style={{ flexDirection: 'column', gap: 3 }}>
        <Heading className="v2-dialogtitle">Import companies</Heading>
        <Helper>
          {[`${add} to add`, skip && `${skip} skipped`, invalid && `${invalid} not usable`].filter(Boolean).join(' · ')}. Nothing you have is changed. New companies start inactive, without auto-scoring.
        </Helper>
      </HeaderRow>
      <div className="v2-scroll" role="list" aria-label="Companies in the file" tabIndex={0} style={{ flex: 1, minHeight: 0, overflow: 'auto' }}>
        {rows.map((c, i) => {
          const [label, tone] = ACTIONS[c.action]
          const sub = c.reason || (c.scrape_urls || []).join(' · ') || 'No career page address'
          return (
            <TableRow key={i} role="listitem" pad="6px 22px" style={{ height: 'auto', minHeight: 40, gap: 12 }}>
              <span style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', gap: 1 }}>
                <span style={{ fontSize: 13, lineHeight: '18px', overflowWrap: 'anywhere' }}>{c.name}</span>
                <Helper style={{ overflowWrap: 'anywhere', ...(c.action === 'invalid' ? { color: 'var(--bad)' } : null) }}>{sub}</Helper>
              </span>
              <Tag tone={tone} style={{ flex: '0 0 auto' }}>{label}</Tag>
            </TableRow>
          )
        })}
      </div>
      <FooterRow bg="page" style={{ flex: '0 0 auto' }}>
        <Button variant="secondary" size="sm" onClick={onClose} style={{ marginLeft: 'auto' }}>Cancel</Button>
        <Button size="sm" onClick={apply} busy={busy} disabled={!add}>{add ? `Add ${plural(add)}` : 'Nothing to add'}</Button>
      </FooterRow>
    </ModalPanel>
  )
}

// The header's "Import / export" menu. `tiers` are the tiers the list is filtered to ([] = all).
export default function CompanyTransfer({ tiers = [], count, onImported, pushToast }) {
  const [open, setOpen] = useState(false)
  const [file, setFile] = useState(null)      // { document, result: the dry run's reply }
  const input = useRef(null)
  const button = useRef(null)
  const close = () => { setOpen(false); button.current?.querySelector('button, [role="button"]')?.focus() }

  const exportFile = async () => {
    close()
    try {
      const { data } = await api.get('/companies/export', { params: tiers.length ? { tiers: tiers.join(',') } : {} })
      save(data)
      pushToast({ kind: 'success', msg: `${plural(data.companies.length)} exported, without notes and résumé choices` })
    } catch (e) { console.error(e); pushToast({ kind: 'error', msg: errMsg(e, 'Could not export the companies') }) }
  }
  const read = async (e) => {
    const picked = e.target.files?.[0]
    e.target.value = ''                        // the same file can be picked again after a fix
    if (!picked) return
    if (picked.size > MAX_BYTES) { pushToast({ kind: 'error', msg: 'This file is too large for a company list' }); return }
    let document
    try { document = JSON.parse(await picked.text()) } catch { pushToast({ kind: 'error', msg: 'This file is not a company list: export one first to see the format' }); return }
    try {
      const { data } = await api.post('/companies/import', { document, dry_run: true })
      setFile({ document, result: data })
    } catch (err) { console.error(err); pushToast({ kind: 'error', msg: errMsg(err, 'Could not read this file') }) }
  }

  return (
    <div ref={button} style={{ position: 'relative' }} onClick={(e) => e.stopPropagation()}
      onKeyDown={(e) => { if (e.key === 'Escape' && open) { e.stopPropagation(); e.nativeEvent.stopImmediatePropagation?.(); close() } }}>
      <Button variant="secondary" onClick={() => setOpen((v) => !v)} ariaHaspopup="menu" ariaExpanded={open}>Import / export</Button>
      <input ref={input} type="file" accept=".json,application/json" onChange={read} aria-label="Company list file" tabIndex={-1} style={{ display: 'none' }} />
      {open && (
        <Menu ariaLabel="Import or export companies" onDismiss={() => setOpen(false)} style={{ position: 'absolute', right: 0, top: '100%', marginTop: 4, width: 270, zIndex: 30 }}>
          <MenuItem onClick={() => { close(); input.current?.click() }} hint="Preview first">Import from a file…</MenuItem>
          <MenuItem onClick={exportFile} disabled={!count} hint={tiers.length ? 'Filtered tiers' : 'All companies'}>Export to a file</MenuItem>
        </Menu>
      )}
      {file && <PreviewModal file={file} onClose={() => setFile(null)} onDone={onImported} pushToast={pushToast} />}
    </div>
  )
}
