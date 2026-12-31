// The parts of a scoring report that need explaining: how the score was made and whether it still
// holds, the requirement table, and what was found, what is open and what is only a preference.
// The wording and the counting are in scoreView.js.
import React from 'react'
import { Button, CheckGlyph, CrossGlyph, Helper, Label, Meter, Segmented, SectionHead, TableHead, TableRow } from '../ui'
import {
  REQUIREMENT_STATUS, blockers, breakdownRows, lines, provenance, requirementClass, requirementCounts,
  requirementEvidence, requirementRows, requirementStatus, requirementSummary,
} from '../scoreView'

const INK = { good: 'var(--good)', warn: 'var(--warn)', bad: 'var(--bad)', neutral: 'var(--muted)' }
const text = { fontSize: 12.5, lineHeight: '18px', color: 'var(--text-2)' }

/** A strip under the score band: the last attempt failed, or the score is out of date. */
export function ScoreStrip({ tone, title, detail, action, onAction, disabled, hint }) {
  return (
    <div data-score-strip style={{ flex: '0 0 auto', display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '4px 10px', padding: '6px 30px 8px 32px', borderTop: '1px solid var(--line-soft)', ...text }}>
      <span style={{ flex: '1 1 240px', minWidth: 0, overflowWrap: 'anywhere' }}>
        <span style={{ color: INK[tone], fontWeight: 600 }}>{title}</span>{detail ? ` ${detail}` : ''}
      </span>
      <Button variant="secondary" size="xs" disabled={disabled} title={hint} onClick={disabled ? undefined : onAction}>{action}</Button>
    </div>
  )
}

/** One résumé's score: depth, model, time, and what to know before trusting the report under it.
 *  `quietStale`: the strip above already says that this score is out of date. `brief`: no notes. */
export function Provenance({ meta, hasReport, onRescore, quietStale, brief }) {
  const p = provenance(meta, hasReport)
  return (
    <div data-provenance style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
      <Helper>{p.line}</Helper>
      {p.stale && !quietStale && (
        <span style={text}><span style={{ color: 'var(--warn)', fontWeight: 600 }}>Out of date:</span> {p.stale}.{' '}
          {onRescore && <Button variant="secondary" size="xs" onClick={onRescore} style={{ display: 'inline-flex', marginLeft: 6, verticalAlign: 'middle' }}>Rescore</Button>}
        </span>
      )}
      {!brief && p.notes.map((n) => <span key={n.text} style={{ ...text, color: n.tone === 'warn' ? 'var(--warn)' : 'var(--text-2)' }}>{n.text}</span>)}
    </div>
  )
}

/** The parts of the score. Only the five standard ones have a known scale (scoreView.breakdownRows). */
export function Breakdown({ breakdown, validation }) {
  return (
    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '11px 30px' }}>
      {breakdownRows(breakdown, validation).map((r) => (
        <div key={r.label} style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
          <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between' }}>
            <span style={{ fontSize: 12.5, color: 'var(--text-2)', textTransform: 'capitalize' }}>{r.label}</span>
            {/* ui: keep — serif 15 breakdown numeral and its inline 11px "/20" unit: data display, not a heading or helper */}
            <span style={{ fontFamily: 'var(--serif)', fontSize: 15 }}>{r.value}{r.max != null && <span style={{ fontSize: 11, color: 'var(--muted)' }}>/{r.max}</span>}</span>
          </div>
          {r.max != null && <Meter value={r.value / r.max} height={1} radius="0" />}
        </div>
      ))}
    </div>
  )
}

function Mark({ status }) {
  const s = REQUIREMENT_STATUS[status]
  return (
    <span style={{ display: 'flex', alignItems: 'center', gap: 6, color: INK[s.tone] }}>
      <span aria-hidden="true" style={{ flex: '0 0 12px', display: 'flex', justifyContent: 'center' }}>
        {status === 'met' ? <CheckGlyph /> : status === 'not_met' ? <CrossGlyph /> : status === 'unverified' ? '?' : '~'}
      </span>
      {s.label}
    </span>
  )
}

/** Every requirement with its status, whether the posting requires or prefers it, and what decides it. */
export function Requirements({ rows, open, onToggle, view, onView }) {
  const c = requirementCounts(rows)
  const views = [{ value: 'all', label: `All ${c.total}` }, { value: 'gaps', label: `Gaps ${c.gaps}` },
    ...(c.unverified ? [{ value: 'unverified', label: `Not verified ${c.unverified}` }] : [])]
  const cur = views.some((v) => v.value === view) ? view : 'all'
  const shown = requirementRows(rows, cur)
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: open ? 9 : 0 }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '6px 11px' }}>
        <SectionHead boxed caret="end" open={open} onToggle={onToggle} style={{ gap: 11, flex: '1 1 auto', minWidth: 0, margin: '-2px -4px' }}>
          <Label>Requirement mapping</Label>
          <Helper>{requirementSummary(c)}</Helper>
        </SectionHead>
        {open && <Segmented variant="inset" ariaLabel="Requirements to show" value={cur} onChange={onView} options={views} style={{ marginLeft: 'auto' }} />}
      </div>
      {open && (
        <div style={{ display: 'flex', flexDirection: 'column' }}>
          <TableHead height="auto" pad="0 0 6px" style={{ gap: 14, alignItems: 'flex-start', background: 'transparent' }}>
            <span style={{ flex: 1.05 }}>Requirement</span><span style={{ flex: 1.1 }}>Evidence</span><span style={{ flex: '0 0 92px' }}>Status</span>
          </TableHead>
          {shown.map((r, k) => (
            // `align="normal"`: a wrapped requirement must not centre against its one-line verdict.
            // `height="auto"`: this row is padded, not fixed.
            <TableRow key={k} height="auto" pad="8px 0" size="md" align="normal" style={{ gap: 14 }}>
              <span style={{ flex: 1.05, minWidth: 0, overflowWrap: 'anywhere' }}>
                {r.requirement}
                {requirementClass(r) && <Helper size="xs" style={{ display: 'block' }}>{requirementClass(r)}</Helper>}
              </span>
              <span style={{ flex: 1.1, minWidth: 0, color: 'var(--muted)', overflowWrap: 'anywhere' }}>
                {requirementEvidence(r) || 'No evidence given'}
                {r.status_note && <span style={{ display: 'block', color: 'var(--warn)' }}>{String(r.status_note)}</span>}
              </span>
              <span style={{ flex: '0 0 92px' }}><Mark status={requirementStatus(r)} /></span>
            </TableRow>
          ))}
          {!shown.length && <Helper style={{ padding: '8px 0' }}>None.</Helper>}
          {c.not_matched > 0 && <Helper size="xs" style={{ paddingTop: 6 }}>“Not matched” comes from an older report: the résumé did not show it. It does not say that you lack it.</Helper>}
        </div>
      )}
    </div>
  )
}

const Box = ({ title, hint, tone, children }) => (
  <div role="group" aria-label={title} style={{ display: 'flex', flexDirection: 'column', gap: 6, padding: '11px 13px', border: `1px solid ${tone === 'bad' ? 'var(--bad)' : 'var(--line)'}`, borderRadius: 'var(--radius-cell)' }}>
    <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'baseline', gap: '2px 10px' }}>
      {/* ui: keep — --bad 10/600 uppercase: neither the ink nor the weight Label carries */}
      <span style={{ fontSize: 10, letterSpacing: '.15em', textTransform: 'uppercase', color: tone === 'bad' ? 'var(--bad)' : 'var(--text-2)', fontWeight: 600 }}>{title}</span>
      <Helper size="xs">{hint}</Helper>
    </div>
    {children}
  </div>
)
const Item = ({ mark, ink, children }) => (
  <div style={{ display: 'flex', gap: 9, ...text }}><span aria-hidden="true" style={{ flex: '0 0 auto', color: ink }}>{mark}</span><span style={{ minWidth: 0, overflowWrap: 'anywhere' }}>{children}</span></div>
)

/** Confirmed blockers, open points and preferences: three boxes, because they mean different things. */
export function Findings({ report }) {
  const hard = blockers(report?.hard_blockers), verify = lines(report?.to_verify), prefs = lines(report?.preference_notes)
  return (
    <>
      {hard.length > 0 && (
        <Box title="Hard blockers" hint="Mandatory requirements that the evidence says are not met" tone="bad">
          {hard.map((b, k) => (
            <Item key={k} mark={b.evidence ? '!' : '?'} ink={b.evidence ? 'var(--bad)' : 'var(--warn)'}>
              {b.kind && <span style={{ fontWeight: 600 }}>{b.kind}: </span>}{b.text}
              {b.evidence ? <Helper style={{ display: 'block' }}>{`Evidence: ${b.evidence}`}</Helper>
                : <span style={{ display: 'block', color: 'var(--warn)' }}>No evidence given: check this</span>}
            </Item>
          ))}
        </Box>
      )}
      {verify.length > 0 && (
        <Box title="To verify" hint="Open points, not rejections">
          {verify.map((v, k) => <Item key={k} mark="?" ink="var(--muted)">{v}</Item>)}
        </Box>
      )}
      {prefs.length > 0 && (
        <Box title="Preferences" hint="How the job fits what you said you want">
          {prefs.map((v, k) => <Item key={k} mark="–" ink="var(--muted)">{v}</Item>)}
        </Box>
      )}
    </>
  )
}
