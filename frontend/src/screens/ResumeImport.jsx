import React, { useRef, useState } from 'react'
import api from '../api'
import { ChoiceModal, DashedAdd, Helper, Label, Tag } from '../ui'

const MAX_MB = 10   // what the server takes (backend/resume_backup.py)
const count = (n, one) => `${n} ${one}${n === 1 ? '' : 's'}`
const reason = (e, fallback) => (typeof e?.response?.data?.detail === 'string' ? `${e.response.data.detail}.` : fallback)

// Reads a JSON backup back: the server checks the file first and says what each résumé becomes, and
// nothing is created until the user agrees. An import only adds résumés.
export default function ImportBackup({ onClose, onDone }) {
  const [file, setFile] = useState(null)       // { name, document }
  const [report, setReport] = useState(null)   // the server's answer to the dry run
  const [busy, setBusy] = useState('')         // '' | 'check' | 'import'
  const [err, setErr] = useState('')
  const picker = useRef(null)

  const pick = async (f) => {
    if (!f || busy) return
    setErr(''); setReport(null); setFile(null)
    if (f.size > MAX_MB * 1024 * 1024) { setErr(`That file is over ${MAX_MB} MB, more than an import takes.`); return }
    setBusy('check')
    try {
      let document
      try { document = JSON.parse(await f.text()) }
      catch { setErr('That file is not a JSON backup. Pick the .json file from Download › JSON backup.'); return }
      const { data } = await api.post('/resumes/import', { document, dry_run: true })
      setFile({ name: f.name, document }); setReport(data)
    } catch (e) { setErr(reason(e, 'The file could not be checked. Try again.')) } finally { setBusy('') }
  }
  const run = async () => {
    setBusy('import'); setErr('')
    try {
      const { data } = await api.post('/resumes/import', { document: file.document, dry_run: false })
      if (!data.ok) { setReport(data); return }
      onDone(data)
    } catch (e) { setErr(reason(e, 'The import failed, and nothing was created. Try again.')) } finally { setBusy('') }
  }

  const rows = report?.resumes || []
  const broken = rows.filter((r) => r.errors?.length).length
  return (
    <ChoiceModal title="Import a backup" sub="Adds the résumés of a JSON backup. The ones you have stay as they are." width="min(540px, 94vw)" bodyMax="min(460px, 60vh)"
      onClose={onClose} action={rows.length ? `Import ${count(rows.length, 'résumé')}` : 'Import'} actionBusy={busy === 'import'} actionDisabled={!report?.ok || !!busy} onAction={run}
      note={err ? <Helper style={{ color: 'var(--bad)' }}><span role="alert">{err}</span></Helper>
        : <span role="status"><Helper style={broken ? { color: 'var(--bad)' } : undefined}>{busy === 'check' ? 'Checking the file…'
          : broken ? `${broken} of ${count(rows.length, 'résumé')} cannot be read, so nothing is imported.`
            : report ? 'Checked. Nothing has been created yet.' : ''}</Helper></span>}>
      <DashedAdd big disabled={!!busy} onClick={() => picker.current?.click()} style={{ padding: '0 11px' }}>
        <span style={{ minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{file ? `${file.name} · choose another…` : 'Choose a backup file…'}</span>
      </DashedAdd>
      {/* cleared after every pick, or picking the same file again fires no change event */}
      {/* ui: keep — hidden <input type="file">, not a rendered field */}
      <input ref={picker} type="file" accept=".json,application/json" aria-label="Backup file" style={{ display: 'none' }}
        onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; pick(f) }} />
      {rows.length > 0 && <Label>In this file</Label>}
      {rows.map((r) => (
        <div key={r.index} style={{ display: 'flex', flexDirection: 'column', gap: 3, padding: '8px 0', borderTop: '1px solid var(--line-soft)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0 }}>
            <span style={{ minWidth: 0, fontSize: 12.5, lineHeight: '18px', fontWeight: 500, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{r.name}</span>
            {r.is_base !== undefined && <Tag tone={r.is_base ? 'neutral' : 'ai'}>{r.is_base ? 'base' : 'tailored'}</Tag>}
          </div>
          {(r.sections > 0 || r.versions > 0) && <Helper>{[r.sections > 0 && count(r.sections, 'added section'), r.versions > 0 && count(r.versions, 'earlier version')].filter(Boolean).join(' · ')}</Helper>}
          {(r.errors || []).map((m, i) => <Helper key={`e${i}`} style={{ color: 'var(--bad)' }}>Cannot be imported: {m}</Helper>)}
          {(r.warnings || []).map((m, i) => <Helper key={`w${i}`} style={{ color: 'var(--warn)' }}>Note: {m}.</Helper>)}
        </div>
      ))}
    </ChoiceModal>
  )
}
