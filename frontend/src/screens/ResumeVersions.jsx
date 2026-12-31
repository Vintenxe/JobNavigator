import React, { useCallback, useEffect, useState } from 'react'
import api from '../api'
import { ago } from '../time'
import { Button, ChoiceModal, Helper, Label } from '../ui'

// Why a version was kept, from backend/resume_versions.py; any other reason is the client's own text.
const REASONS = {
  tailor: 'The text it was tailored from',
  review: 'Before a tailoring review was applied',
  restore: 'Before an earlier version was put back',
  edit: 'Kept by you',
}
const errorText = (e, what) => `${what}${typeof e?.response?.data?.detail === 'string' ? ` — ${e.response.data.detail}` : '.'}`

// The earlier versions of a résumé. `beforeAction` stores an edit still on its way, so that what
// is kept, or replaced, is what the user sees. `onRestored` gets the résumé as it is after a restore.
export default function VersionsModal({ id, templates, beforeAction, onRestored, onClose }) {
  const [rows, setRows] = useState(null)
  const [busy, setBusy] = useState('')
  const [msg, setMsg] = useState(null)   // { bad?, text }
  const load = useCallback(() => api.get(`/resumes/${id}/versions`)
    .then(({ data }) => setRows(Array.isArray(data) ? data : []))
    .catch((e) => { setRows([]); setMsg({ bad: true, text: errorText(e, 'Could not load the versions') }) }), [id])
  useEffect(() => { load() }, [load])

  const run = async (key, fn, failed) => {
    if (busy) return
    setBusy(key); setMsg(null)
    try {
      // an unsaved edit would be lost: it is neither in the résumé nor in a version
      if ((await beforeAction?.()) === false) { setMsg({ bad: true, text: 'Your last edit is not saved yet. Try again once it is.' }); return }
      await fn()
    } catch (e) { setMsg({ bad: true, text: errorText(e, failed) }) } finally { setBusy('') }
  }
  const keep = () => run('keep', async () => {
    const before = rows?.[0]?.id
    await api.patch(`/resumes/${id}`, { snapshot: true, reason: 'edit' })
    const { data } = await api.get(`/resumes/${id}/versions`)
    setRows(data || [])
    setMsg({ text: data?.[0]?.id === before ? 'Nothing changed since the newest version, so no other one was kept.' : 'This version is kept.' })
  }, 'Could not keep this version')
  const restore = (v) => run(v.id, async () => {
    const { data } = await api.post(`/resumes/${id}/versions/${v.id}/restore`)
    onRestored(data)
  }, 'Could not put this version back')

  const template = (v) => templates.find((t) => t.id === v.template)?.name || v.template
  return (
    <ChoiceModal title="Earlier versions" sub="Up to 20 are kept for each résumé. The oldest go first." width="min(520px, 94vw)"
      cancel="Close" onClose={onClose} bodyMax="min(460px, 60vh)"
      note={<span role={msg?.bad ? 'alert' : 'status'}><Helper style={msg?.bad ? { color: 'var(--bad)' } : undefined}>{msg?.text || 'Putting one back keeps the present state here too.'}</Helper></span>}>
      <Button variant="secondary" size="sm" busy={busy === 'keep'} disabled={!!busy} onClick={keep} style={{ alignSelf: 'flex-start' }}>Keep the present version</Button>
      {rows && rows.length === 0 && !msg?.bad && <Helper>No earlier versions yet. One is kept when you apply a tailoring review.</Helper>}
      {rows?.length > 0 && <Label>Newest first</Label>}
      {(rows || []).map((v) => {
        const when = v.created_at ? new Date(v.created_at).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : ''
        return (
          <div key={v.id} style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '8px 0', borderTop: '1px solid var(--line-soft)' }}>
            <div style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', gap: 1 }}>
              <span style={{ fontSize: 12.5, lineHeight: '18px', fontWeight: 500 }}>{REASONS[v.reason] || v.reason}</span>
              <Helper>{[when, ago(v.created_at), template(v)].filter(Boolean).join(' · ')}</Helper>
            </div>
            <Button size="xs" variant="secondary" busy={busy === v.id} disabled={!!busy} ariaLabel={`Put back the version of ${when}`} onClick={() => restore(v)}>Put back</Button>
          </div>
        )
      })}
    </ChoiceModal>
  )
}
