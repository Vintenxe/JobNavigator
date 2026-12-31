import React from 'react'
import { Button, FooterRow, Heading, HeaderRow, Helper, IconButton, Label, ModalPanel, Tag, Textarea } from '../ui'
import { reviewCounts } from '../resumeReview'

// The tailoring review: what the copy changed, the questions tailoring left, and what it did not use.

// The server marks a suggestion that is not a question, so that it can be shown as a claim nobody confirmed.
const UNVERIFIED = /^unverified:\s*/i
const count = (n, one) => `${n} ${one}${n === 1 ? '' : 's'}`

// One question of the tailoring. It is never added as it stands: the text field starts empty, and
// only what the user writes there becomes a bullet. `value` is that text, undefined while closed.
// With `onAdd` it stands alone in the editor; without, the review applies the answer at the end.
export function Suggestion({ text, of, value, onValue, onAdd, onDismiss }) {
  const claim = UNVERIFIED.test(text)
  const open = value !== undefined
  const ready = open && !!value.trim()
  return (
    // ui: keep — the dashed --warn-line edge of something that is not in the document
    <div style={{ display: 'flex', flexDirection: 'column', gap: 7, padding: '9px 11px', border: '1px dashed var(--warn-line)', background: 'var(--warn-soft)', borderRadius: 'var(--radius-field)' }}>
      <div style={{ display: 'flex', alignItems: 'flex-start', gap: 8, flexWrap: 'wrap' }}>
        <Tag tone="warn" style={{ background: 'none', padding: '2px 0' }}>{claim ? 'unverified' : 'question'}</Tag>
        <span style={{ flex: '1 1 180px', minWidth: 0, fontSize: 12.5, lineHeight: '19px', color: 'var(--text-2)', overflowWrap: 'anywhere' }}>{text.replace(UNVERIFIED, '')}</span>
      </div>
      {open ? (
        <>
          <Textarea autoFocus rows={2} value={value} onChange={onValue} ariaLabel={`Your own words, for a bullet under ${of}`}
            placeholder="Write what you did, in your own words" />
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <Helper style={{ flex: '1 1 180px', minWidth: 0 }}>
              {onAdd ? `Only your text is added, as a bullet under ${of}.` : ready ? `Your text becomes a bullet under ${of} when you finish.` : 'Left empty, nothing is added.'}
            </Helper>
            {onAdd && <Button size="xs" disabled={!ready} onClick={onAdd}>Add bullet</Button>}
            <Button size="xs" variant="secondary" onClick={() => onValue(undefined)}>{onAdd ? 'Cancel' : 'Skip'}</Button>
          </div>
        </>
      ) : (
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <Helper style={{ flex: '1 1 180px', minWidth: 0 }}>
            {claim ? 'Your résumé does not show this. If it is true, write it in your own words.' : 'Not in the résumé. Answer it to add a bullet in your own words.'}
          </Helper>
          <Button size="xs" variant="secondary" ariaLabel={`Answer: ${text}`} onClick={() => onValue('')}>Answer…</Button>
          {onDismiss && <Button size="xs" variant="ghost" ariaLabel={`Dismiss: ${text}`} onClick={onDismiss}>Dismiss</Button>}
        </div>
      )}
    </div>
  )
}

// [state while kept, state when declined, the button to decline, the button to take that back]
const WORDS = {
  modified: ['applied', 'declined', 'Decline', 'Keep the change'],
  added: ['added', 'declined', 'Decline', 'Keep the change'],
  removed: ['left out', 'put back', 'Put back', 'Leave it out'],
  moved: ['reordered', 'declined', 'Decline', 'Keep the change'],
}
function Change({ c, off, onToggle }) {
  const [kept, undone, decline, keep] = WORDS[c.kind]
  // declined, the two runs trade places: what counts now is the base text
  const out = off ? c.added : c.removed
  const now = off ? c.removed : c.added
  return (
    // ui: keep — --change-* marks text changed by tailoring; a declined one goes back to the page ground
    <div style={{ border: `1px solid ${off ? 'var(--line)' : 'var(--change-soft)'}`, borderRadius: 'var(--radius-card)', padding: '11px 13px', display: 'flex', flexDirection: 'column', gap: 7, background: off ? 'var(--bg)' : 'var(--change-bg)', boxShadow: off ? undefined : 'var(--change-edge)' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <Label>{c.where}</Label>
        <Tag tone={off ? 'neutral' : c.kind === 'removed' ? 'warn' : 'accent'}>{off ? undone : kept}</Tag>
        <Button size="xs" variant="secondary" style={{ marginLeft: 'auto' }} ariaLabel={`${off ? keep : decline}: ${c.where}`} onClick={onToggle}>{off ? keep : decline}</Button>
      </div>
      <span style={{ fontSize: 12.5, lineHeight: '20px', color: 'var(--text-2)', overflowWrap: 'anywhere' }}>
        {c.note}
        {c.before}
        {out && <del style={{ background: 'var(--bad-soft)', opacity: 0.75, borderRadius: 'var(--radius-mark)', padding: '0 3px' }}>{out}</del>}
        {out && now ? ' ' : ''}
        {now && <ins style={{ background: off ? 'var(--surface-2)' : 'var(--change-soft)', textDecoration: 'none', borderRadius: 'var(--radius-mark)', padding: '0 3px' }}>{now}</ins>}
        {c.after}
      </span>
    </div>
  )
}

const Group = ({ title, help, children }) => (
  <section aria-label={title} style={{ display: 'flex', flexDirection: 'column', gap: 9 }}>
    <div style={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
      <Heading size={15}>{title}</Heading>
      <Helper style={{ textWrap: 'pretty' }}>{help}</Helper>
    </div>
    {children}
  </section>
)

// `choices` ({ declined, answers }) belongs to the screen, so closing the review to look at the
// résumé does not lose a half-written answer.
export function ReviewModal({ changes, choices, onChoices, busy, onClose, onApply }) {
  const { declined, answers } = choices
  const n = reviewCounts(changes)
  const live = changes.filter((c) => c.kind in WORDS)
  const undone = live.filter((c) => declined[c.key]).length
  const answered = changes.filter((c) => c.kind === 'suggested' && answers[c.key]?.trim()).length
  const setAnswer = (key) => (v) => {
    const next = { ...answers }
    if (v === undefined) delete next[key]; else next[key] = v
    onChoices({ declined, answers: next })
  }
  const summary = [
    n.changes && (undone ? `${undone} of ${count(n.changes, 'change')} declined` : `${count(n.changes, 'change')} kept`),
    n.questions && `${answered} of ${count(n.questions, 'question')} answered`,
  ].filter(Boolean).join(' · ')
  return (
    <ModalPanel width="min(920px, 94vw)" title="Review the tailored copy" trapFocus onClose={onClose} zIndex={60} style={{ height: 'min(760px, 90vh)', overflow: 'hidden' }}>
      <HeaderRow align="center" style={{ gap: 10 }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 2, minWidth: 0 }}>
          <Heading className="v2-dialogtitle">Review the tailored copy</Heading>
          <Helper>Nothing here changes the résumé it was made from. The copy as it is now is kept under Earlier versions.</Helper>
        </div>
        <IconButton onClick={onClose} title="Close" style={{ marginLeft: 'auto' }}>✕</IconButton>
      </HeaderRow>
      <div className="v2-scroll" style={{ flex: 1, overflow: 'auto', padding: '15px 22px', display: 'flex', flexDirection: 'column', gap: 20, minHeight: 0 }}>
        {changes.length === 0 && <Helper>Nothing to review.</Helper>}
        {live.length > 0 && (
          <Group title="Changes" help="Already in the copy. Decline one to put the base text back.">
            {live.map((c) => (
              <Change key={c.key} c={c} off={!!declined[c.key]} onToggle={() => onChoices({ answers, declined: { ...declined, [c.key]: !declined[c.key] } })} />
            ))}
          </Group>
        )}
        {n.questions > 0 && (
          <Group title="Questions" help="Tailoring found these missing for the job. None of them is in the copy, and a question you leave open is dropped when you finish.">
            {changes.filter((c) => c.kind === 'suggested').map((c) => (
              <div key={c.key} style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                <Label>{c.where}</Label>
                <Suggestion text={c.text} of={c.where.split(' · ').slice(1).join(' · ')} value={answers[c.key]} onValue={setAnswer(c.key)} />
              </div>
            ))}
          </Group>
        )}
        {n.unused > 0 && (
          <Group title="Not used" help="The AI wrote these, and your résumé does not show them. They are not in the copy.">
            {changes.filter((c) => c.kind === 'unused').map((c) => (
              <div key={c.key} style={{ border: '1px solid var(--line)', borderRadius: 'var(--radius-card)', padding: '11px 13px', display: 'flex', flexDirection: 'column', gap: 5, background: 'var(--bg)' }}>
                <Label>{c.where}</Label>
                <span style={{ fontSize: 12.5, lineHeight: '20px', color: 'var(--text-2)', overflowWrap: 'anywhere' }}><del>{c.text}</del></span>
                {c.reason && <Helper>{c.reason}.</Helper>}
                {c.kept && <Helper>In the copy instead: {c.kept}</Helper>}
              </div>
            ))}
          </Group>
        )}
      </div>
      <FooterRow bg="recessed">
        <Helper><span role="status">{summary}</span></Helper>
        <Button size="sm" busy={busy} onClick={onApply} style={{ marginLeft: 'auto' }}>Done reviewing</Button>
      </FooterRow>
    </ModalPanel>
  )
}
