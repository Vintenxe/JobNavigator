import React, { useState, useEffect, useRef, useCallback, useMemo } from 'react'
import ClosedMark from '../ClosedMark'
import { useParams, useNavigate } from 'react-router-dom'
import api from '../api'
import { track } from '../telemetry'
import { useFlushBeforeSwitch } from '../accounts'
import '../theme.css'
import { useToasts, ToastStack } from '../Toast'
import ConfirmDialog from '../ConfirmDialog'
import { downloadErrorReason, downloadName } from '../download'
import { useEscape, useSingleOpen, setFlashToast, fetchRunOutcome, runFailed, runFailureReason, useSettled, NBSP } from '../hooks'
import { useTitle } from '../useTitle'
import { createSaver } from '../autosave'
import { applyReview, computeChanges, reviewLabel, reviewSummary } from '../resumeReview'
import { hasOwnLayout } from '../resumeLayout'
import { loadDemo } from '../demoHooks'
// The résumé-content editors are shared with /persona (a Persona's
// resume_content is the same shape as a Resume's json_data).
import { EMPTY, resumeSectionNames, makeMutators, SectionShell, SectionEditor, BandRule } from './ResumeSections'
import SectionList from './SectionList'
import ResumeName from './ResumeName'
import { ReviewModal } from './ResumeReview'
import VersionsModal from './ResumeVersions'
import { Band, Button, Check, ChoiceCard, ChoiceModal, ChoiceRow, HeaderRow, Helper, IconButton, Input, Label, Menu, MenuHead, MenuItem, Link, Mono, NavLink, Notice, Pill, Rule, ScoreRing, Spinner, Surface, Textarea, ToolbarTrigger } from '../ui'
import TailorNotes from './TailorNotes'

const timeAgo = (s) => {
  if (!s) return ''
  const m = Math.floor((Date.now() - new Date(s).getTime()) / 60000)
  if (m < 1) return 'just now'; if (m < 60) return `${m}m ago`
  const h = Math.floor(m / 60); if (h < 24) return `${h}h ago`
  return `${Math.floor(h / 24)}d ago`
}

// Shared field/section components live in ResumeSections.jsx so /persona can reuse them.
// Tracks tailoring-changes acknowledgement in localStorage (per-user UI state); promote to json_data if it must survive a browser change.
const REVIEWED_KEY = 'jobnavigator_v2_resume_reviewed'
const readReviewed = () => { try { const a = JSON.parse(localStorage.getItem(REVIEWED_KEY)); return Array.isArray(a) ? a : [] } catch { return [] } }
const forgetReviewed = (rid) => { try { localStorage.setItem(REVIEWED_KEY, JSON.stringify(readReviewed().filter((x) => x !== rid))) } catch { /* ignore */ } }
const markReviewed = (rid) => { try { localStorage.setItem(REVIEWED_KEY, JSON.stringify([...readReviewed().filter((x) => x !== rid), rid].slice(-300))) } catch { /* ignore */ } }

const CHANGED = 'changed by tailoring'
const NO_CHOICES = { declined: {}, answers: {} }
const HIDDEN_NOTE = 'Hidden sections are left out of the preview, downloads, scoring and tailoring.'

export default function ResumeEditor() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [doc, setDoc] = useState(null)
  const [data, setData] = useState(null)
  const [templates, setTemplates] = useState([])
  const [template, setTemplate] = useState('')
  const [format, setFormat] = useState('letter')
  const [savedAt, setSavedAt] = useState(null)
  const [saving, setSaving] = useState(false)
  const [unsaved, setUnsaved] = useState(false)     // the last save failed; what it held is still owed
  const [pages, setPages] = useState(null)          // { count, fill } of the last preview
  const [versionsOpen, setVersionsOpen] = useState(false)
  const [choices, setChoices] = useState(NO_CHOICES)   // the review in progress
  const [applying, setApplying] = useState(false)
  const [pdfUrl, setPdfUrl] = useState(null)
  const [open, setOpen] = useState(() => {
    try { const s = JSON.parse(localStorage.getItem('jobnavigator_v2_resume_sections')); if (Array.isArray(s)) return new Set(s) } catch { /* ignore */ }
    return new Set(['Experience'])
  })
  const [tplOpen, setTplOpen] = useState(false)
  const [fmtOpen, setFmtOpen] = useState(false)
  const [tailorOpen, setTailorOpen] = useState(false)
  const [reviewOpen, setReviewOpen] = useState(false)
  const [reviewed, setReviewed] = useState(false)   // tailoring changes acknowledged for this copy
  const [pdfErr, setPdfErr] = useState(false)      // last preview render failed
  const [pdfNonce, setPdfNonce] = useState(0)      // Retry re-arms the preview effect
  const [baseData, setBaseData] = useState(null)   // parent json_data (for diff + inline marks)
  const [jobData, setJobData] = useState(null)     // the copy's job (cv_scores, status)
  const [tracers, setTracers] = useState([])
  const [coverExists, setCoverExists] = useState(false)
  const [baseCopyCount, setBaseCopyCount] = useState(null)
  const [scoring, setScoring] = useState(false)
  const [headMenu, setHeadMenu] = useState(false)
  const [renaming, setRenaming] = useState(false)   // the top-bar name is an input
  const [confirm, setConfirm] = useState(null)   // v2 dialog, not window.confirm
  const [jobErr, setJobErr] = useState(false)   // the linked job failed to load
  const [parentName, setParentName] = useState(null)   // the base this copy came from
  const [tailorChain, setTailorChain] = useState('light')   // 'light' | 'full' | null
  const pdfTimer = useRef(null)
  const pendingRef = useRef([])   // [{baseId, jobId, company, since}]

  const isCopy = doc && !doc.is_base

  // The ⋯ head menu closes on backdrop click but needs Escape too, like every modal it can open.
  // Safe unconditionally: menu items call setHeadMenu(false) before opening a modal, so they never race for one keypress.
  useEscape(() => setHeadMenu(false), headMenu)

  const { toasts, push: pushToast, dismiss: dismissToast, dropUndo } = useToasts()

  // Background tailoring: watches the launched run on /monitor/active by scope key
  // `{base}:{job|freeform}` (routes_resumes.py) and reports when it's gone — matched by scope rather than parent_id+job_id, since a persona tailor has parent_id null and a freeform one has no job at all.
  useEffect(() => {
    const iv = setInterval(async () => {
      if (!pendingRef.current.length) return
      let live
      try { const { data } = await api.get('/monitor/active'); live = (data || []).filter((r) => r.job_type === 'tailor_resume').map((r) => r.scope_key) }
      catch { return }
      const done = []
      pendingRef.current = pendingRef.current.filter((p) => {
        if (live.includes(p.scope)) { p.seen = true; return true }
        if (Date.now() - p.since > 120000) return false            // give up after 2m
        if (!p.seen && Date.now() - p.since < 8000) return true    // not started yet ≠ finished
        done.push(p); return false
      })
      if (!done.length) return
      let list = []
      try { const { data } = await api.get('/resumes', { params: { is_base: false } }); list = data || [] } catch {}
      // Leaving /monitor/active only means the run ended, not that it succeeded.
      // Check the run's real status before picking which toast to show.
      for (const p of done) {
        const since = p.since - 1000
        const mine = list.filter((r) => new Date(r.updated_at).getTime() >= since)
        // a job-linked run is identified by its job; a freeform one by being the
        // newest job-less copy written since the run started
        const hit = p.jobId
          ? mine.find((r) => String(r.job_id) === String(p.jobId))
          : mine.filter((r) => !r.job_id).sort((a, b) => new Date(b.updated_at) - new Date(a.updated_at))[0]
        const run = await fetchRunOutcome(p.runId, 'tailor_resume')
        if (runFailed(run)) {
          pushToast({ kind: 'error', msg: `Tailoring failed — ${runFailureReason(run)}` })
          continue
        }
        const msg = p.company ? `Tailored copy for ${p.company} is ready.` : 'Tailored copy from your pasted description is ready.'
        if (hit) pushToast({ kind: 'success', msg, action: 'Open ↗', onAction: () => navigate(`/resumes/${hit.id}`) })
        else if (run) pushToast({ kind: 'success', msg: 'Tailoring finished.', action: 'Résumés ↗', onAction: () => navigate('/resumes') })
        // run unknown and no copy found: say exactly that rather than claim either way
        else pushToast({ kind: 'progress', spin: false, ttl: 6000, msg: 'Tailoring finished, but the copy could not be located.', action: 'Résumés ↗', onAction: () => navigate('/resumes') })
      }
    }, 3000)
    return () => clearInterval(iv)
  }, [pushToast, navigate])

  const runTailor = useCallback(async ({ baseId, jobId, jobDescription, company, notes }) => {
    setTailorOpen(false)
    try {
      const { data: started } = await api.post('/resumes/tailor', { base_resume_id: baseId, job_id: jobId || undefined, job_description: jobDescription || undefined, notes: notes?.trim() || undefined })
      track('tailor_started', { from: jobId ? 'job' : 'pasted' })
      // the run_id lets the watcher read the run's real status
      pendingRef.current.push({ scope: `${baseId}:${jobId || 'freeform'}`, runId: started?.run_id || null, jobId: jobId || null, company: company || null, since: Date.now() })
      pushToast({ kind: 'progress', msg: company ? `Tailoring for ${company}… runs in the background.` : 'Tailoring from a pasted description… runs in the background.' })
    } catch (e) {
      if (e.response?.status === 409) pushToast({ kind: 'error', msg: 'Already tailoring for that job.' })
      else pushToast({ kind: 'error', msg: e.response?.data?.detail || 'Tailoring failed to start.' })
    }
  }, [pushToast])

  // Re-tailor keeps this copy's job but swaps what it's built from: either re-run
  // the tailoring LLM against another base, or take a plain copy for fresh tracer links.
  const runRetailor = useCallback(async ({ mode, baseId, notes }) => {
    setTailorOpen(false)
    const company = jobData?.company || 'this job'
    try {
      if (mode === 'copy') {
        const { data } = await api.post('/resumes/copy', { base_resume_id: baseId, job_id: doc.job_id })
        pushToast({ kind: 'success', msg: `Copy created for ${company}.`, action: 'Open ↗', onAction: () => navigate(`/resumes/${data.id}`) })
      } else {
        const { data: started } = await api.post('/resumes/tailor', { base_resume_id: baseId, job_id: doc.job_id, notes: notes?.trim() || undefined })
        track('tailor_started', { from: 'job' })
        pendingRef.current.push({ scope: `${baseId}:${doc.job_id}`, runId: started?.run_id || null, jobId: doc.job_id, company, since: Date.now() })
        pushToast({ kind: 'progress', msg: `Tailoring for ${company}… runs in the background.` })
      }
    } catch (e) {
      if (e.response?.status === 409) pushToast({ kind: 'error', msg: 'Already tailoring for that job.' })
      else pushToast({ kind: 'error', msg: e.response?.data?.detail || 'Could not start.' })
    }
  }, [doc, jobData, pushToast, navigate])

  // Closes both pickers on any outside click (each picker stops its own clicks) and on Escape.
  // Escape is marked handled so a modal opened over them isn't closed by the same keypress.
  useEffect(() => {
    if (!tplOpen && !fmtOpen) return undefined
    const close = () => { setTplOpen(false); setFmtOpen(false) }
    const onKey = (e) => { if (e.key === 'Escape' && !e.defaultPrevented) { e.preventDefault(); close() } }
    document.addEventListener('click', close)
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('click', close); document.removeEventListener('keydown', onKey) }
  }, [tplOpen, fmtOpen])
  // app-wide single-open: these two share one "close" already; broadcasting it
  // through the same registry Select uses means opening a Select elsewhere (or
  // this app's cron preset, or a Feed filter) closes these too, and vice versa.
  useSingleOpen(tplOpen || fmtOpen, () => { setTplOpen(false); setFmtOpen(false) })

  useEffect(() => { setReviewed(readReviewed().includes(id)); setChoices(NO_CHOICES); setReviewOpen(false); setVersionsOpen(false); setPages(null); setBaseData(null) }, [id])

  useEffect(() => {
    let alive = true
    // Opened again with an edit that is not stored yet: the screen shows the edit, not the older
    // text, because the edit is still sent with the next change.
    const before = saver.pending(id)
    api.get(`/resumes/${id}`).then(({ data: d }) => {
      if (!alive) return
      const now = { ...d, ...before, ...saver.pending(id) }
      setDoc(d); setData(now.json_data || EMPTY); setTemplate(now.template || ''); setFormat(now.page_format || 'letter'); setSavedAt(d.updated_at)
      dropUndo()
    }).catch((e) => {
      // A missing/deleted/malformed id lands on the shelf silently otherwise, indistinguishable from pressing "‹ Résumés".
      // This screen unmounts, so the message is handed to the shelf instead of pushed here.
      setFlashToast({ kind: 'error', msg: e.response?.status === 404 ? 'That résumé no longer exists.' : 'Couldn’t load that résumé.' })
      navigate('/resumes')
    })
    return () => { alive = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, navigate])

  // The preview toolbar's pickers wait on this list so the Template trigger doesn't paint
  // the raw id then rename itself a moment later; pairs with the `!doc` gate below.
  const { ready: tplReady } = useSettled([
    () => api.get('/resumes/templates').then(({ data }) => setTemplates(data || [])).catch((e) => { console.error(e); pushToast({ kind: 'error', msg: 'Could not load the layouts — the picker is empty.' }) }),
  ])

  // A job-linked tailor chains a score of the new copy (routes_resumes.py reads
  // `tailor_auto_quick_score` and maps it this way) — surfaced here so the extra LLM call isn't invisible.
  useEffect(() => {
    api.get('/settings').then(({ data }) => {
      const v = String(data?.tailor_auto_quick_score ?? 'light').trim().toLowerCase()
      setTailorChain(['off', 'false', 'no', '0'].includes(v) ? null : v === 'full' ? 'full' : 'light')
    }).catch(() => { /* silent: the note falls back to the seeded default */ })
  }, [])

  // The document these context loaders belong to — a response that arrives after
  // the user has moved to another résumé is dropped.
  const docIdRef = useRef(null)
  docIdRef.current = doc ? String(doc.id) : null

  // A copy tailored from the Persona has no base to compare with, and still has questions to answer.
  const changes = useMemo(() => (isCopy && data ? computeChanges(baseData, data) : []), [isCopy, baseData, data])
  const changedSections = useMemo(() => {
    const said = {}
    for (const c of changes) if (c.section && said[c.section] !== CHANGED) said[c.section] = c.kind === 'suggested' ? 'questions to answer' : CHANGED
    return said
  }, [changes])

  // copy job context: score/delta, tracers, cover-letter existence
  const loadJobCtx = useCallback(() => {
    if (!doc || doc.is_base || !doc.job_id) return Promise.resolve()
    const mine = String(doc.id)
    return Promise.all([
      api.get(`/jobs/${doc.job_id}`).then(({ data: j }) => { if (docIdRef.current === mine) { setJobData(j); setJobErr(false) } }).catch(() => { if (docIdRef.current === mine) setJobErr(true) }),
      api.get(`/cover-letters`, { params: { job_id: doc.job_id } }).then(({ data }) => { if (docIdRef.current === mine) setCoverExists((data || []).length > 0) }).catch(() => { /* silent: only picks the wording of the cover-letter step */ }),
    ])
  }, [doc])

  // Everything the context band shows about a copy (fit ring, "Tailored for…" line,
  // base link, status/tracer line, next-step button) settles as one instead of rewriting itself twice.
  const { ready: ctxReady } = useSettled([
    // parent base data for the diff/marks (tailored copies only); copy count for a base
    () => {
      if (doc && doc.is_base) {
        const mine = String(doc.id)
        setBaseData(null)
        return api.get('/resumes', { params: { is_base: false } }).then(({ data }) => { if (docIdRef.current === mine) setBaseCopyCount((data || []).filter((r) => String(r.parent_id) === mine).length) }).catch(() => { /* silent: an auxiliary count in the band; absent it simply doesn't render */ })
      }
      if (doc && doc.parent_id) {
        const mine = String(doc.id)
        return api.get(`/resumes/${doc.parent_id}`).then(({ data: p }) => { if (docIdRef.current === mine) { setBaseData(p.json_data || null); setParentName(p.name || null) } }).catch(() => { /* silent: the diff marks and the base name degrade to the name heuristic */ })
      }
      setBaseData(null); setParentName(null)
      return null
    },
    () => {
      if (!doc || doc.is_base) { setJobData(null); setTracers([]); setJobErr(false); return null }
      if (!doc.job_id) { setJobData(null); setJobErr(false) }   // no job to load, so no failure to report
      const mine = String(doc.id)
      return Promise.all([
        loadJobCtx(),
        api.get(`/resumes/${id}/tracer-stats`).then(({ data }) => { if (docIdRef.current === mine) setTracers(data || []) }).catch(() => { /* silent: an optional click-count suffix on the band line */ }),
      ])
    },
  ], doc ? String(doc.id) : '')

  // A copy tailored from a pasted description has no Job row — the JD lives on the
  // copy (json_data._tailor_context) and so does its score (json_data._score), which makes it scoreable.
  const freeformJd = ((data && data._tailor_context && data._tailor_context.job_description) || '').trim()
  const jobless = !!doc && !doc.is_base && !doc.job_id

  const scores = useMemo(() => {
    if (doc && !doc.is_base && !doc.job_id) {
      const t = data && data._score && typeof data._score.Tailored === 'number' ? Math.round(data._score.Tailored) : null
      return { tailored: t, base: null, delta: null }
    }
    const cs = jobData?.cv_scores || {}
    const tailored = typeof cs['Tailored'] === 'number' ? Math.round(cs['Tailored']) : null
    const others = Object.entries(cs).filter(([k, v]) => k !== 'Tailored' && typeof v === 'number').map(([, v]) => v)
    const base = others.length ? Math.round(Math.max(...others)) : null
    return { tailored, base, delta: tailored != null && base != null ? tailored - base : null }
  }, [jobData, doc, data])

  const runScore = useCallback(async (depth) => {
    if (!doc?.job_id && !freeformJd) { pushToast({ kind: 'error', msg: 'This copy has no job and no saved description to score against.' }); return }
    setHeadMenu(false); setScoring(true)
    // Watches the run (scope `{job}:resume:{resume}`, routes_resumes.py) rather than
    // polling cv_scores.Tailored directly, which would match a re-score's stale value on the first tick.
    const scope = doc.job_id ? `${doc.job_id}:resume:${id}` : `resume:${id}`
    try {
      const { data: started } = await api.post(`/resumes/${id}/score-check`, { depth })
      track('score_run', { depth })
      const runId = started?.run_id || null   // identifies the run below
      pushToast({ kind: 'progress', msg: `Scoring (${depth}) — runs in the background.` })
      const t0 = Date.now()
      let seen = false
      const iv = setInterval(async () => {
        try {
          if (Date.now() - t0 > 180000) { clearInterval(iv); setScoring(false); return }   // a run that never ends
          const { data: runs } = await api.get('/monitor/active')
          const live = (runs || []).some((r) => r.job_type === 'score_resume' && r.scope_key === scope)
          if (live) { seen = true; return }
          if (!seen && Date.now() - t0 < 8000) return   // not started yet ≠ finished
          clearInterval(iv); setScoring(false)
          // Leaving /monitor/active isn't "it worked" — check run status before reading the score.
          // A failed re-score leaves the previous score on the job, which would otherwise read as a fresh success.
          const run = await fetchRunOutcome(runId, 'score_resume')
          if (runFailed(run)) { pushToast({ kind: 'error', msg: `Scoring failed — ${runFailureReason(run)}` }); return }
          if (!doc.job_id) {
            // the score of a job-less copy lands on the copy itself — merge just that
            // key back so edits made while it ran are not overwritten
            const { data: r } = await api.get(`/resumes/${id}`)
            const sc0 = r?.json_data?._score?.Tailored
            setData((prev) => ({ ...prev, _score: r?.json_data?._score }))
            if (typeof sc0 === 'number') pushToast({ kind: 'success', msg: `Scored: ${Math.round(sc0)}` })
            else pushToast({ kind: 'error', msg: 'Scoring finished without a score — try again.' })
            return
          }
          const { data: j } = await api.get(`/jobs/${doc.job_id}`)
          setJobData(j)
          const cs = j?.cv_scores || {}
          const sc = typeof cs['Tailored'] === 'number' ? Math.round(cs['Tailored']) : null
          const others = Object.entries(cs).filter(([k, v]) => k !== 'Tailored' && typeof v === 'number').map(([, v]) => v)
          const b = others.length ? Math.round(Math.max(...others)) : null
          if (sc == null) pushToast({ kind: 'error', msg: 'Scoring finished without a score — try again.' })
          else pushToast({ kind: 'success', msg: `Scored: ${sc}${b != null ? ` (${sc - b >= 0 ? '+' : ''}${sc - b} vs base)` : ''}` })
        } catch { if (Date.now() - t0 > 90000) { clearInterval(iv); setScoring(false) } }
      }, 3000)
    } catch (e) { setScoring(false); pushToast({ kind: 'error', msg: e.response?.status === 409 ? 'Already scoring this copy.' : (e.response?.data?.detail || 'Scoring failed to start.') }) }
  }, [doc, id, pushToast, freeformJd])

  const markApplied = useCallback(async () => {
    if (!doc?.job_id) return
    setHeadMenu(false)
    try { await api.patch(`/jobs/${doc.job_id}`, { status: 'applied' }); loadJobCtx(); pushToast({ kind: 'success', msg: 'Marked applied.' }) } catch { pushToast({ kind: 'error', msg: 'Could not mark applied.' }) }
  }, [doc, loadJobCtx, pushToast])

  const deleteResume = useCallback(() => {
    setHeadMenu(false)
    setConfirm({
      title: `Delete “${doc.name}”?`,
      body: doc.is_base ? 'Its tailored copies will be removed too.' : undefined,
      label: 'Delete', danger: true,
      onConfirm: async () => {
        setConfirm(null)
        try { await api.delete(`/resumes/${id}`); navigate('/resumes') } catch { pushToast({ kind: 'error', msg: 'Delete failed.' }) }
      },
    })
  }, [doc, id, navigate, pushToast])

  // Saves on its own (not through the debounced persist): `persist` keeps one pending patch,
  // so a rename sent through it would replace an unsaved json_data edit.
  // Both setDoc calls check the id: the request can end after the user opens another résumé.
  const rename = useCallback(async (value) => {
    setRenaming(false)
    const next = (value || '').trim()
    if (!next || next === doc.name) return
    const mine = String(doc.id), prev = doc.name
    const setName = (n) => setDoc((d) => (d && String(d.id) === mine ? { ...d, name: n } : d))
    setName(next)
    try { await api.patch(`/resumes/${mine}`, { name: next }); setSavedAt(new Date().toISOString()) }
    catch (e) { setName(prev); pushToast({ kind: 'error', msg: `Rename failed — ${e.response?.data?.detail || e.message || 'try again'}.` }) }
  }, [doc, pushToast])
  const startRename = () => { setHeadMenu(false); setRenaming(true) }

  const goCover = () => { setHeadMenu(false); navigate(`/cover-letters?resume=${id}${doc.job_id ? `&job=${doc.job_id}` : ''}`) }

  // the "one next step" stage for a tailored copy: Score is offered only when there's
  // something to score against; a copy with neither a job nor a saved description skips straight to the cover letter.
  const stage = useMemo(() => {
    if (!isCopy) return null
    if (changes.length && !reviewed) return { label: reviewLabel(changes), act: () => setReviewOpen(true) }
    const scoreable = !!doc.job_id || !!freeformJd
    if (scoreable && scores.tailored == null) return { label: scoring ? 'Scoring…' : 'Score the result', act: () => runScore('full') }
    if (!coverExists) return { label: '✉ Write cover letter', act: goCover }
    if (!doc.job_id) return { label: 'Ready ✓', act: null, done: true }
    if (jobData?.status !== 'applied') return { label: 'Mark applied', act: markApplied }
    return { label: 'Applied ✓', act: null, done: true }
  }, [isCopy, doc, freeformJd, changes, reviewed, scores.tailored, scoring, coverExists, jobData, runScore, markApplied]) // eslint-disable-line

  // ── saving ──────────────────────────────────────────────────────────────────
  // Edits are saved half a second after the last one (autosave.js). The row is the open document's,
  // not the route's: while another résumé is loading, the one on screen is still the old one.
  const failed = useRef(null)
  failed.current = (e) => pushToast({ kind: 'error', msg: `Save failed — your last edit is not stored. ${e.response?.data?.detail || e.message || ''}`.trim(), action: 'Try again', onAction: () => { setSaving(true); saver.flush() } })
  const [saver] = useState(() => createSaver({
    send: (rid, patch) => api.patch(`/resumes/${rid}`, patch),
    onChange: (ok) => { setSaving(false); setUnsaved(!ok); if (ok) setSavedAt(new Date().toISOString()) },
    onError: (e) => { console.error(e); failed.current(e) },
  }))
  const persist = useCallback((patch) => {
    if (!docIdRef.current) return
    setSaving(true)
    saver.save(docIdRef.current, patch)
  }, [saver])
  const flushSave = saver.flush
  useFlushBeforeSwitch(flushSave)
  useEffect(() => {
    // Closing the tab hands the edit to the browser. One too large for that needs the page: the
    // browser then asks whether to leave, and staying lets the save finish.
    const onLeave = (e) => { if (!saver.unload((rid) => `/resumes/${rid}`)) { saver.flush(); e.preventDefault(); e.returnValue = '' } }
    window.addEventListener('beforeunload', onLeave)
    return () => { window.removeEventListener('beforeunload', onLeave); saver.flush() }
  }, [saver])
  const onData = useCallback((next) => { setData(next); persist({ json_data: next }) }, [persist])
  const pickTemplate = (t) => { setTemplate(t); setTplOpen(false); persist({ template: t }) }
  const pickFormat = (f) => { setFormat(f); setFmtOpen(false); persist({ page_format: f }) }

  // live PDF preview — one request at a time (abort the in-flight render before the
  // next so overlapping edits don't hammer /pdf or race the tracer-link writer)
  const pdfAbort = useRef(null)
  useEffect(() => {
    if (!doc) return undefined
    let stale = false
    clearTimeout(pdfTimer.current)
    pdfTimer.current = setTimeout(async () => {
      // the PDF is made from the stored résumé, so the edit has to be there first
      await saver.settle()
      if (stale) return   // edited again meanwhile: that edit draws its own preview
      if (pdfAbort.current) pdfAbort.current.abort()
      const ac = new AbortController(); pdfAbort.current = ac
      try {
        const r = await api.get(`/resumes/${id}/pdf`, { responseType: 'arraybuffer', params: { template, format }, signal: ac.signal })
        const url = URL.createObjectURL(new Blob([r.data], { type: __DEMO__ ? 'text/html' : 'application/pdf' }))
        setPdfUrl((prev) => { if (prev) URL.revokeObjectURL(prev); return url })
        setPdfErr(false)
        const count = parseInt(r.headers?.['x-page-count'], 10), fill = parseInt(r.headers?.['x-last-page-fill'], 10)
        setPages(count > 0 ? { count, fill: Number.isFinite(fill) ? fill : null } : null)
      } catch (e) {
        if (e.code === 'ERR_CANCELED' || e.name === 'CanceledError') return
        // Clears the preview on failure instead of leaving a stale PDF that looks current.
        console.error('pdf', e)
        setPdfUrl((prev) => { if (prev) URL.revokeObjectURL(prev); return null })
        setPdfErr(true); setPages(null)
      }
    }, 800)
    return () => { stale = true; clearTimeout(pdfTimer.current) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, template, format, doc, id, pdfNonce])
  useEffect(() => () => { if (pdfUrl) URL.revokeObjectURL(pdfUrl) }, [pdfUrl])

  // Ends the review with one save, which also keeps the copy as it was under Earlier versions.
  const finishReview = useCallback(async () => {
    const rid = docIdRef.current
    setApplying(true)
    await flushSave()   // the version kept is the stored text, so the last edit has to be stored first
    if (docIdRef.current !== rid) { setApplying(false); return }
    const next = applyReview(baseData, data || EMPTY, choices)
    setData(next); dropUndo()
    saver.save(rid, { json_data: next, snapshot: true, reason: 'review' })
    const ok = await flushSave()
    setApplying(false)
    if (docIdRef.current !== rid) return
    setReviewOpen(false); setChoices(NO_CHOICES)
    markReviewed(rid); setReviewed(true)   // the diff survives; the acknowledgement is what advances the stage
    if (ok) pushToast({ kind: 'success', msg: 'Review finished. The copy as it was is under Earlier versions.' })
  }, [baseData, data, choices, saver, flushSave, pushToast, dropUndo])
  const beforeVersions = () => { dropUndo(); return flushSave() }
  const restored = (r) => {
    saver.forget(String(r.id)); setUnsaved(false)   // what was put back replaces any edit not sent yet
    setDoc(r); setData(r.json_data || EMPTY); setTemplate(r.template || ''); setFormat(r.page_format || 'letter'); setSavedAt(r.updated_at)
    forgetReviewed(String(r.id)); setReviewed(false); setChoices(NO_CHOICES)
    setVersionsOpen(false)
    pushToast({ kind: 'success', msg: 'The earlier version is back. The one it replaced is under Earlier versions.' })
  }

  // ── json_data mutation (mirrors v1 ResumeContentEditor) ────────────────────
  useTitle(doc?.name)
  const { mutate, setField } = makeMutators(data, onData)
  const toggle = (name) => setOpen((p) => {
    const n = new Set(p); n.has(name) ? n.delete(name) : n.add(name)
    try { localStorage.setItem('jobnavigator_v2_resume_sections', JSON.stringify([...n])) } catch { /* ignore */ }
    return n
  })

  // Reserves the chrome's shape while the document loads, instead of a bare "Loading…"
  // that collapses the screen then jumps to the real layout once the doc lands.
  if (!doc || !data) {
    return (
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0 }}>
        <HeaderRow pad="10px 24px" bg="surface" soft align="center">
          <span style={{ fontSize: 14, lineHeight: '20px' }}>{NBSP}</span>
        </HeaderRow>
        <div style={{ flex: 1, display: 'flex', minHeight: 0 }}>
          <section style={{ flex: '0 0 47%', borderRight: '1px solid var(--line)' }} />
          <Surface as="section" radius="none" style={{ flex: 1, minWidth: 0 }} />
        </div>
      </div>
    )
  }

  const settings = resumeSectionNames(doc).includes('Settings')
  const picked = templates.find((t) => t.id === template)
  const tplLabel = picked?.name || template || 'Template'
  const fixedOrder = picked?.supports_sections === false && hasOwnLayout(data)

  return (
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0 }}>
      {/* top bar */}
      <HeaderRow pad="10px 24px" bg="surface" soft align="center">
        <NavLink onClick={() => navigate('/resumes')} style={{ whiteSpace: 'nowrap' }}>‹ Résumés</NavLink>
        <span style={{ color: 'var(--line)' }}>|</span>
        {/* ui: keep — Tag-role uppercase badge (bg + r99, not a Label); case/tracking read --label-case/--label-tracking-scale so an alt skin can turn both off */}
        <span style={{ fontSize: 9.5, letterSpacing: 'calc(.08em * var(--label-tracking-scale))', textTransform: 'var(--label-case)', padding: '2px 7px', borderRadius: 'var(--radius-control)', background: isCopy ? 'var(--ai-soft)' : 'var(--surface-2)', color: isCopy ? 'var(--ai)' : 'var(--muted)' }}>{isCopy ? 'tailored' : 'base'}</span>
        <ResumeName name={doc.name} editing={renaming} onEdit={() => setRenaming(true)} onDone={rename} />
        <Helper style={{ marginLeft: 'auto', whiteSpace: 'nowrap', ...(unsaved && !saving ? { color: 'var(--bad)' } : null) }}>
          {saving ? 'Saving…' : unsaved ? <>Last edit not saved · <Link className="v2-tight" onClick={() => { setSaving(true); saver.flush() }}>Try again</Link></>
            : savedAt ? `saved ${timeAgo(savedAt)} · autosaves` : 'autosaves'}
        </Helper>
      </HeaderRow>

      {/* sub-band: base vs copy */}
      {isCopy ? (
        <HeaderRow pad="9px 24px" bg="recessed" align="center" style={{ gap: 13 }}>
          {ctxReady && scores.tailored != null && (
            <ScoreRing value={scores.tailored} size="sm" />
          )}
          <div style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', gap: 1 }}>
            {/* Both lines keep their boxes (18px + Helper's own) while the four context requests
                are in flight, so the band is at final height from the first frame. */}
            <div style={{ fontSize: 12.5, fontWeight: 500, color: 'var(--text-2)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', minWidth: 0, lineHeight: '18px' }}>
              {!ctxReady ? NBSP : <>
              {jobData?.company
                ? <>Tailored for <span style={{ color: 'var(--text)' }}>{jobData.company}{jobData.title ? ` — ${jobData.title}` : ''}</span><ClosedMark jobId={doc.job_id} /></>
                : (jobless && freeformJd ? 'Tailored from a pasted description' : 'Tailored copy')}
              {doc.parent_id && (() => {
                // A freeform copy has no "→" to split on, so the name heuristic returns the
                // copy's own name; prefer the fetched parent name and use the split only until it lands.
                const baseName = parentName || ((doc.name || '').includes('→') ? (doc.name || '').split('→')[0].trim() : '') || 'base'
                const dfg = scores.delta == null ? undefined : (scores.delta >= 0 ? 'var(--accent)' : 'var(--warn)')
                return (
                  <>
                    <BandRule />
                    <NavLink onClick={() => navigate(`/resumes/${doc.parent_id}`)} title={`Open the ${baseName} base résumé this was tailored from`} style={{ position: 'relative', top: '1px' }}>
                      {scores.delta != null && <span style={{ color: dfg, fontWeight: 600 }}>{scores.delta >= 0 ? '+' : ''}{scores.delta} </span>}
                      <span style={{ color: 'var(--accent)' }}>based on {baseName} ↗</span>
                    </NavLink>
                  </>
                )
              })()}
              </>}
            </div>
            <Helper style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
              {/* Distinguishes "not scored yet" from "can't be scored" and "job failed to load".
                  Tracer counts are part of the same settle, so the line doesn't grow a tail after the fact. */}
              {!ctxReady ? NBSP : <>
              {jobErr ? 'Couldn’t load the linked job.'
                : jobless && !freeformJd ? 'No job or description linked, so this copy can’t be scored.'
                  : (changes.length && !reviewed ? `to review: ${reviewSummary(changes)}` : scores.tailored == null ? 'not scored yet' : 'ready')}
              {tracers.length > 0 && <> · tracked links: {tracers.map((t) => `${t.source_label} ${t.clicks}`).join(' · ')}</>}
              </>}
            </Helper>
          </div>
          {ctxReady && stage && (
            <Button onClick={() => stage.act && stage.act()} disabled={stage.done} title={stage.done ? 'All steps done' : 'Next step'}>
              {scoring && <Spinner size={11} color="currentColor" />}
              {stage.label}
            </Button>
          )}
          <div style={{ position: 'relative', flex: '0 0 auto' }}>
            <IconButton size={36} on={headMenu} ariaExpanded={headMenu} ariaHaspopup="menu"
              onClick={() => setHeadMenu((v) => !v)} title="More">⋯</IconButton>
            {headMenu && (
              <>
                <div onClick={() => setHeadMenu(false)} style={{ position: 'fixed', inset: 0, zIndex: 44 }} />
                <Menu ariaLabel="Résumé actions" style={{ position: 'absolute', top: '100%', right: 0, marginTop: 5, zIndex: 45, width: 244 }}>
                  <MenuHead>This copy</MenuHead>
                  <MenuItem icon="✦" hint="adds a copy" onClick={() => { setHeadMenu(false); setTailorOpen(true) }}>Re-tailor…</MenuItem>
                  <MenuItem icon="◎" hint="score only" onClick={() => runScore('light')}>Score again · light</MenuItem>
                  <MenuItem icon="◎" hint="with report" onClick={() => runScore('full')}>Score again · full</MenuItem>
                  {changes.length > 0 && <MenuItem icon="≋" hint={`${changes.length}`} onClick={() => { setHeadMenu(false); setReviewOpen(true) }}>Review changes</MenuItem>}
                  <MenuItem icon="↺" onClick={() => { setHeadMenu(false); setVersionsOpen(true) }}>Earlier versions…</MenuItem>
                  <MenuItem icon="✎" onClick={startRename}>Rename</MenuItem>
                  <Rule style={{ margin: '4px 8px' }} />
                  <MenuHead>Job</MenuHead>
                  {/* `hint` slots deliberately empty: they read as single-letter
                      shortcuts (the Feed really binds f/j/s/x/e/o), and nothing on
                      this screen implements c/e/a — its only key handlers are
                      Escape and ⌘B inside a bullet (R4-T2B-05). Binding them here
                      is not a one-liner: the editor is a page of text fields, so a
                      bare letter key needs a target/isContentEditable guard first. */}
                  <MenuItem icon="✉" onClick={goCover}>Cover letter</MenuItem>
                  {doc.job_id && <MenuItem icon="↗" onClick={() => navigate(`/feed?job=${doc.job_id}`)}>Open in feed</MenuItem>}
                  {doc.job_id && <MenuItem icon="✓" onClick={markApplied}>Mark applied</MenuItem>}
                  <MenuItem danger icon="✕" onClick={deleteResume}>Delete copy</MenuItem>
                </Menu>
              </>
            )}
          </div>
        </HeaderRow>
      ) : (
        <HeaderRow pad="9px 24px" bg="recessed" align="center" style={{ gap: 13, fontSize: 12.5, color: 'var(--text-2)' }}>
          {/* The copy count is part of the context settle; the whole sentence waits on ctxReady
              (not just the count) so it paints once instead of inserting the clause later. */}
          <span>{!ctxReady ? NBSP : <>Base résumé · {baseCopyCount != null && <><span style={{ color: 'var(--text)', fontWeight: 500 }}>{baseCopyCount} tailored cop{baseCopyCount === 1 ? 'y' : 'ies'}</span> · </>}edits here affect new copies only</>}</span>
          <Button variant="ai" onClick={() => setTailorOpen(true)} style={{ marginLeft: 'auto' }}>✦ Tailor for a job…</Button>
          {/* Bases get the same ⋯ → Delete as copies (the confirm dialog already warns copies go too).
              Worded "Delete résumé" here since this document is the base and deleting it takes every copy with it. */}
          <div style={{ position: 'relative', flex: '0 0 auto', marginLeft: 8 }}>
            <IconButton size={36} on={headMenu} ariaExpanded={headMenu} ariaHaspopup="menu"
              onClick={() => setHeadMenu((v) => !v)} title="More">⋯</IconButton>
            {headMenu && (
              <>
                <div onClick={() => setHeadMenu(false)} style={{ position: 'fixed', inset: 0, zIndex: 44 }} />
                <Menu ariaLabel="Résumé actions" style={{ position: 'absolute', top: '100%', right: 0, marginTop: 5, zIndex: 45, width: 244 }}>
                  <MenuHead>This base</MenuHead>
                  <MenuItem icon="✦" hint="adds a copy" onClick={() => { setHeadMenu(false); setTailorOpen(true) }}>Tailor for a job…</MenuItem>
                  <MenuItem icon="↺" onClick={() => { setHeadMenu(false); setVersionsOpen(true) }}>Earlier versions…</MenuItem>
                  <MenuItem icon="✎" onClick={startRename}>Rename</MenuItem>
                  <MenuItem danger icon="✕" onClick={deleteResume}>Delete résumé</MenuItem>
                </Menu>
              </>
            )}
          </div>
        </HeaderRow>
      )}

      {/* two-pane */}
      <div style={{ flex: 1, display: 'flex', minHeight: 0 }}>
        {/* left: sections */}
        <section className="v2-scroll" style={{ flex: '0 0 47%', borderRight: '1px solid var(--line)', overflow: 'auto', padding: '14px 20px 24px', display: 'flex', flexDirection: 'column', gap: 10 }}>
          <SectionList data={data} mutate={mutate} setField={setField} baseData={baseData} open={open} onToggle={toggle}
            changed={changedSections} hiddenNote={HIDDEN_NOTE} askConfirm={setConfirm}
            onError={(msg) => pushToast({ kind: 'error', msg })}
            onRemoved={(msg, undo) => pushToast({ kind: 'undo', msg, action: 'Undo', onAction: undo })}>
            {settings && (
              <div style={{ marginTop: 10 }}>
                <SectionShell name="Settings" open={open.has('Settings')} onToggle={() => toggle('Settings')}>
                  <SectionEditor name="Settings" data={data} setField={setField} />
                </SectionShell>
              </div>
            )}
          </SectionList>
        </section>

        {/* right: PDF preview */}
        <Surface as="section" radius="none" style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', minHeight: 0 }}>
          {/* wraps rather than overflowing, like the cover-letter editor's identical toolbar */}
          <HeaderRow pad="8px 20px" align="center" style={{ flexWrap: 'wrap', rowGap: 6 }}>
            <Label>PDF preview</Label>
            {/* template picker — the container swallows its own clicks so the document closer below can't undo the toggle */}
            {/* ui: keep — the two 9px muted ▾ carets below are the PDF-preview toolbar's own paper scale (below Helper's tolerance) */}
            {/* both triggers wait for the template list; the row's height is the Download link's, so nothing moves when they land */}
            {tplReady && <div style={{ position: 'relative' }} onClick={(e) => e.stopPropagation()}>
              <ToolbarTrigger label="Template" value={tplLabel} line="inherit" title="Résumé template"
                onClick={() => { setTplOpen((v) => !v); setFmtOpen(false) }} />
              {tplOpen && (
                  <Menu role="listbox" ariaLabel="Résumé template" className="v2-scroll" style={{ position: 'absolute', top: '100%', left: 0, marginTop: 5, zIndex: 21, width: 190, maxHeight: 300, overflow: 'auto' }}>
                    {templates.map((t) => <MenuItem key={t.id} role="option" ariaSelected={t.id === template} selected={t.id === template} onClick={() => pickTemplate(t.id)}>{t.name}</MenuItem>)}
                  </Menu>
              )}
            </div>}
            {/* format */}
            {tplReady && <div style={{ position: 'relative' }} onClick={(e) => e.stopPropagation()}>
              <ToolbarTrigger label="Paper" value={format === 'a4' ? 'A4' : 'US Letter'} line="inherit" title="Paper size"
                onClick={() => { setFmtOpen((v) => !v); setTplOpen(false) }} />
              {fmtOpen && (
                  <Menu role="listbox" ariaLabel="Paper size" style={{ position: 'absolute', top: '100%', left: 0, marginTop: 5, zIndex: 21, width: 130 }}>
                    {[['letter', 'US Letter'], ['a4', 'A4']].map(([v, l]) => <MenuItem key={v} role="option" ariaSelected={v === format} selected={v === format} onClick={() => pickFormat(v)}>{l}</MenuItem>)}
                  </Menu>
              )}
            </div>}
            {/* always there, so that the count is announced when it changes */}
            <span role="status" style={{ minWidth: 0 }}>
              {pages && <Helper style={pages.count > 1 ? { color: 'var(--warn)' } : undefined}>{pageNote(pages)}</Helper>}
            </span>
            <DownloadMenu id={id} template={template} format={format} beforeDownload={flushSave} onError={(msg) => pushToast({ kind: 'error', msg })} />
          </HeaderRow>
          {(fixedOrder || unsaved) && (
            <Notice style={{ margin: '10px 20px' }}>
              {unsaved && <Helper>The preview does not show your last edit, because it is not saved.</Helper>}
              {fixedOrder && <Helper>{tplLabel} prints its own sections in its own order. Your order, section names and added sections do not print with it. Hidden sections are still left out. Pick another template to print them.</Helper>}
            </Notice>
          )}
          <Surface radius="none" style={{ flex: 1, minHeight: 0, position: 'relative' }}>
            {pdfUrl && <iframe title="pdf" src={`${pdfUrl}#view=FitH`} style={{ width: '100%', height: '100%', border: 'none' }} />}
            {pdfErr && !pdfUrl && (
              <div style={{ position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 9, color: 'var(--muted)', fontSize: 12.5 }}>
                <span>Preview failed — the PDF could not be rendered.</span>
                <Pill size="sm" onClick={() => setPdfNonce((n) => n + 1)}>Retry</Pill>
              </div>
            )}
          </Surface>
        </Surface>
      </div>

      {tailorOpen && (isCopy
        ? <RetailorModal doc={doc} job={jobData} chain={tailorChain} onClose={() => setTailorOpen(false)} onRun={runRetailor} pushToast={pushToast} />
        : <TailorModal doc={doc} chain={tailorChain} onClose={() => setTailorOpen(false)} onRun={runTailor} pushToast={pushToast} />)}
      {reviewOpen && <ReviewModal changes={changes} choices={choices} onChoices={setChoices} busy={applying} onClose={() => setReviewOpen(false)} onApply={finishReview} />}
      {versionsOpen && <VersionsModal id={id} templates={templates} beforeAction={beforeVersions} onRestored={restored} onClose={() => setVersionsOpen(false)} />}
      {confirm && <ConfirmDialog {...confirm} onCancel={() => setConfirm(null)} />}

      <ToastStack toasts={toasts} onClose={dismissToast} />
    </div>
  )
}

// "1 page", "Runs onto page 2 (18% of it)", "3 pages, the last 40% full".
const pageNote = ({ count, fill }) => (count === 1 ? '1 page'
  : count === 2 ? `Runs onto page 2${fill == null ? '' : ` (${fill}% of it)`}`
    : `${count} pages${fill == null ? '' : `, the last ${fill}% full`}`)

// ── Download (PDF / Word / JSON) ────────────────────────────────────────────────────
// The preview toolbar's Download button and its menu; the Word export is based on work by
// @mrAlishah. Each choice goes through axios and saves the blob, like the cover-letter
// download, so the X-API-Key header travels and a failed export is an error toast rather
// than a JSON page in a new tab. The current template and paper ride along, so a fresh
// pick that the debounced save hasn't stored yet is still what downloads. `beforeDownload`
// sends an edit the debounced save still owes, so the file has the last keystroke (R30 D-06).
export function DownloadMenu({ id, template, format, onError, beforeDownload }) {
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  useEscape(() => setOpen(false), open)
  const download = async (kind) => {
    setOpen(false); setBusy(true)
    try {
      if ((await beforeDownload?.()) === false) { onError?.('Nothing was downloaded, because your last edit is not saved yet.'); return }
      const backup = kind === 'json'
      const r = backup
        ? await api.get('/resumes/export', { responseType: 'blob', params: { ids: id, versions: true } })
        : await api.get(`/resumes/${id}/${kind}`, { responseType: 'blob', params: { template, format } })
      if (!backup) track('resume_exported', { format: kind, template })
      if (__DEMO__ && kind === 'pdf') {   // the demo prints the rendered template through the browser
        const { printHtml, blobText } = await loadDemo('pdf.js')
        await printHtml(await blobText(r.data)); return
      }
      const url = URL.createObjectURL(r.data)
      const a = document.createElement('a')
      a.href = url; a.download = downloadName(r.headers?.['content-disposition'], `Resume.${kind}`)
      document.body.appendChild(a); a.click(); a.remove()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (e) {
      console.error(e)
      const reason = await downloadErrorReason(e)
      onError?.(({ docx: 'Could not download the Word document', json: 'Could not download the backup' }[kind] || 'Could not download the PDF') + (reason ? ` — ${reason}` : '.'))
    } finally { setBusy(false) }
  }
  // Overrides keep the toolbar's own 29px height and 12px label.
  return (
    <div style={{ position: 'relative', flex: '0 0 auto', marginLeft: 'auto' }}>
      <Button size="sm" busy={busy} ariaHaspopup="menu" ariaExpanded={open} onClick={() => setOpen((v) => !v)}
        style={{ minWidth: 0, height: 29, gap: 6, fontSize: 12 }}>↓ Download</Button>
      {open && (
        <Menu ariaLabel="Download résumé" onDismiss={() => setOpen(false)}
          style={{ position: 'absolute', top: '100%', right: 0, marginTop: 5, zIndex: 45, width: 178 }}>
          <MenuItem hint=".pdf" hintMono onClick={() => download('pdf')}>PDF</MenuItem>
          <MenuItem hint=".docx" hintMono onClick={() => download('docx')}>Word</MenuItem>
          <MenuItem hint=".json" hintMono title="Everything in this résumé with its earlier versions. Résumés › New résumé reads it back." onClick={() => download('json')}>JSON backup</MenuItem>
        </Menu>
      )}
    </div>
  )
}

// ── re-tailor (a tailored copy) ──────────────────────────────────────────────
// The job is already decided; what's open is which base to work from, and whether
// to run the tailoring LLM or just take an exact copy for a fresh set of tracer links.
function RetailorModal({ doc, job, chain, onClose, onRun, pushToast }) {
  const [mode, setMode] = useState('tailor')
  const [bases, setBases] = useState([])
  const [persona, setPersona] = useState(false)
  const [baseId, setBaseId] = useState(doc.parent_id || 'persona')
  // the notes this copy was tailored with, so a re-tailor starts from them
  const [notes, setNotes] = useState(doc.json_data?._tailor_notes || '')

  useEffect(() => {
    // an empty list with a disabled button says nothing about why, so surface load failures via toast
    api.get('/resumes', { params: { is_base: true } }).then(({ data }) => setBases(data || [])).catch((e) => { console.error(e); pushToast?.({ kind: 'error', msg: 'Could not load your base résumés — there is nothing to re-tailor from.' }) })
    api.get('/persona').then(({ data }) => setPersona(Object.keys(data?.resume_content || {}).length > 0)).catch((e) => { console.error(e); pushToast?.({ kind: 'error', msg: 'Could not load your Persona — it will not be offered as a source.' }) })
  }, [pushToast])

  // /resumes/copy takes a Resume row; the Persona isn't one, so it can only be tailored from, never copied.
  const options = [
    ...(persona ? [{ id: 'persona', name: 'Persona', note: 'your full profile' }] : []),
    ...bases.map((b) => ({ id: String(b.id), name: b.name, note: 'base résumé' })),
  ]
  const disabled = (id) => mode === 'copy' && id === 'persona'
  const canRun = !!baseId && !disabled(baseId)

  const MODES = [
    ['tailor', '✦ Tailor', 'Rewrites bullets against this job description'],
    ['copy', 'Copy', 'Exact copy of the base, with its own tracked links'],
  ]

  return (
    <ChoiceModal
      title="Re-tailor for this job"
      sub={<>{job?.company ? `${job.company}${job.title ? ` — ${job.title}` : ''}` : 'the job this copy is for'} · adds a new copy</>}
      subClamp onClose={onClose}
      note={<>
        <Helper>{mode === 'tailor' ? 'Runs in the background' : 'Instant — no LLM call'}</Helper>
        {mode === 'tailor' && <Helper size="xs" style={{ textWrap: 'pretty' }}>{chainNote(chain)}</Helper>}
      </>}
      action={mode === 'tailor' ? '✦ Re-tailor' : 'Make copy'} actionVariant={mode === 'tailor' ? 'ai' : 'primary'} actionDisabled={!canRun}
      onAction={() => onRun({ mode, baseId, notes })}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        <Label>How</Label>
        <div style={{ display: 'flex', gap: 7 }}>
          {MODES.map(([id, label, hint]) => (
            <ChoiceCard key={id} on={mode === id} label={label} hint={hint} title={hint} onClick={() => setMode(id)} />
          ))}
        </div>
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        <Label>From which base</Label>
        {options.map((o) => (
          <ChoiceRow key={o.id} on={String(baseId) === String(o.id)} disabled={disabled(o.id)}
            title={disabled(o.id) ? 'Persona is not a résumé, so it can’t be copied. Use Tailor instead.' : undefined}
            label={o.name}
            hint={String(doc.parent_id || 'persona') === String(o.id) ? 'current base' : o.note}
            onClick={() => setBaseId(o.id)} />
        ))}
        {options.length === 0 && <Band interactive={false} style={{ padding: 12 }}><Helper>No base résumés yet.</Helper></Band>}
      </div>
      {mode === 'tailor' && <PromptWarning persona={String(baseId) === 'persona'} />}
      {mode === 'tailor' && <TailorNotes value={notes} onChange={setNotes} />}
    </ChoiceModal>
  )
}

// The tailor endpoint chains a score of the copy it just made — a second LLM call the
// modals should mention. Reads the setting that controls it; the control itself stays in Settings › AI.
const chainNote = (chain) => (chain
  ? `Also scores the copy afterwards at ${chain} depth · 1 more LLM call · change under Settings › AI`
  : 'Scoring after tailoring is off')

// A tailoring prompt the user wrote, or one kept from an older release, may still ask for made-up
// facts. It is theirs, so it is not changed; what is said here is what to expect and where to fix it.
function PromptWarning({ persona }) {
  const [prompts, setPrompts] = useState([])
  useEffect(() => {
    api.get('/resumes/tailor-prompt-status').then(({ data }) => setPrompts(data?.prompts || [])).catch(() => { /* silent: a hint only */ })
  }, [])
  if (!prompts.find((p) => p.key === (persona ? 'persona_tailor_prompt' : 'cv_tailor_prompt'))?.invites_invention) return null
  return (
    <Notice>
      <Helper style={{ textWrap: 'pretty' }}>
        Your tailoring prompt still asks the AI to make up facts. Numbers and skills your résumé does not show are left out, but read the changes closely. To stop it, reset the prompt in Settings.
      </Helper>
    </Notice>
  )
}

// ── tailor modal (job picker + freeform + persona) ───────────────────────────
function TailorModal({ doc, chain, onClose, onRun, pushToast }) {
  const baseId = doc.id
  const [jobs, setJobs] = useState([])
  const [existing, setExisting] = useState(new Set())
  const [q, setQ] = useState('')
  const [pick, setPick] = useState(null)
  const [jd, setJd] = useState('')
  const [notes, setNotes] = useState('')
  // baseId is always the base's own id, never 'persona', so this box simply starts unticked.
  const [personaBase, setPersonaBase] = useState(false)

  useEffect(() => {
    api.get('/jobs', { params: { status: 'saved,applied,new', sort_by: 'date', limit: 60, brief: 1 } })
      // empty with no explanation would read as "you have no saved jobs", which may not be true
      .then(({ data }) => setJobs((data.jobs || data.items || data || []))).catch((e) => { console.error(e); pushToast?.({ kind: 'error', msg: 'Could not load your jobs — paste a description instead.' }) })
    api.get('/resumes', { params: { is_base: false } })
      .then(({ data }) => setExisting(new Set((data || []).filter((r) => String(r.parent_id) === String(baseId)).map((r) => String(r.job_id))))).catch(() => { /* silent: drives only the “✦ exists” hint on a row */ })
  }, [baseId, pushToast])

  const baseName = (r) => (typeof r === 'string' ? r : r?.name)
  const jobScore = (j) => {
    const cs = j.cv_scores || {}
    for (const k of [doc.name, 'Tailored']) if (typeof cs[k] === 'number') return Math.round(cs[k])
    const nums = Object.values(cs).filter((v) => typeof v === 'number')
    return nums.length ? Math.round(Math.max(...nums)) : null
  }
  const t = q.trim().toLowerCase()
  const list = jobs.filter((j) => !t || `${j.title} ${j.company}`.toLowerCase().includes(t))
    .sort((a, b) => (['saved', 'applied'].includes(b.status) ? 1 : 0) - (['saved', 'applied'].includes(a.status) ? 1 : 0))

  const canRun = !!(pick || jd.trim())
  const chosen = jobs.find((j) => String(j.id) === String(pick))
  const run = () => onRun({ baseId: personaBase ? 'persona' : baseId, jobId: pick, jobDescription: pick ? '' : jd.trim(), company: chosen?.company, notes })

  return (
    // bodyGap 12 (not the shell's default 13) is this modal's own spacing.
    <ChoiceModal
      title={<>Tailor {doc.name} for a job</>}
      sub="Changes are applied automatically. You can decline any of them afterwards."
      bodyGap={12} onClose={onClose}
      note={<>
        <Helper>Runs in the background</Helper>
        {/* the chain only fires for a job-linked tailor (routes_resumes.py:
            `if chain_depth and job_id`), so a freeform run says nothing */}
        {pick && <Helper size="xs" style={{ textWrap: 'pretty' }}>{chainNote(chain)}</Helper>}
      </>}
      action="✦ Tailor" actionVariant="ai" actionDisabled={!canRun} onAction={run}>
      <Check checked={personaBase} onChange={setPersonaBase} label="Tailor from Persona instead of this base" />
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        <Label>Pick a job · saved and scored first</Label>
        <Input value={q} onChange={setQ} placeholder="Search jobs…" ariaLabel="Search jobs" />
        {list.slice(0, 40).map((j) => {
          const sc = jobScore(j), has = existing.has(String(j.id))
          return (
            <ChoiceRow key={j.id} on={String(pick) === String(j.id)}
              label={j.title} sub={<>{j.company} · {j.status}</>}
              onClick={() => { setPick(j.id); setJd('') }}
              trail={<>
                {sc != null && <Mono title="This base's fit on that job" line={16} tone="accent" style={{ flex: '0 0 auto' }}>{sc}</Mono>}
                {has && <span title="A tailored copy already exists — tailoring again adds another" style={{ flex: '0 0 auto', fontSize: 9, lineHeight: '14px', color: 'var(--warn)' }}>✦ exists</span>}
              </>} />
          )
        })}
        {list.length === 0 && <Band interactive={false} style={{ padding: 12 }}><Helper>No jobs match — paste a description below instead.</Helper></Band>}
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
        <Label>…or a freeform job description</Label>
        <Textarea value={jd} onChange={(v) => { setJd(v); if (v.trim()) setPick(null) }} rows={3}
          placeholder="Paste a job description. The copy will not be linked to a job in the Feed." ariaLabel="Freeform job description"
          style={{ borderStyle: 'dashed' }} />
      </div>
      <PromptWarning persona={personaBase} />
      <TailorNotes value={notes} onChange={setNotes} />
    </ChoiceModal>
  )
}
