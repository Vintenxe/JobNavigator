// The parts of the Feed's report and details that carry meaning in words: statuses, blockers, unknowns.
import { describe, it, expect, vi, afterEach } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { Breakdown, Findings, Provenance, Requirements } from '../screens/ScoreReport'
import JobFacts from '../screens/JobFacts'

afterEach(() => cleanup())

describe('requirement table', () => {
  const rows = [
    { requirement: 'Linux', status: 'met', matched: true, classification: 'required', evidence: 'Ran Linux' },
    { requirement: 'Clearance', status: 'unverified', matched: false, evidence: null },
    { requirement: 'Citizenship', matched: false, cv_match: null, severity: 'required' },
  ]
  it('writes each status, and unknown is not drawn as a rejection', () => {
    render(<Requirements rows={rows} open onToggle={() => {}} view="all" onView={() => {}} />)
    expect(screen.getByText('1 of 3 met · 1 not matched · 1 not verified')).toBeTruthy()
    const status = screen.getByText('Not verified', { selector: 'span' })
    expect(status.style.color).toBe('var(--muted)'); expect(status.querySelector('svg')).toBeNull()
    const old = screen.getByText('Not matched', { selector: 'span' })
    expect(old.style.color).toBe('var(--warn)'); expect(old.querySelector('svg')).toBeNull()
    expect(screen.queryByText('Not met')).toBeNull()
    expect(screen.getAllByText('Required')).toHaveLength(2)
    expect(screen.getByText(/It does not say that you lack it/)).toBeTruthy()
  })
  it('a corrected row says why', () => {
    const note = 'Changed from met: your profile lists Security+ as in progress.'
    render(<Requirements rows={[{ requirement: 'Security+', status: 'not_met', matched: false, evidence: 'Studying', status_note: note }]} open onToggle={() => {}} view="all" onView={() => {}} />)
    expect(screen.getByText(note)).toBeTruthy(); expect(screen.getByText('Not met', { selector: 'span' })).toBeTruthy()
  })
  it('a stored view without rows falls back to all', () => {
    render(<Requirements rows={[rows[0]]} open onToggle={() => {}} view="unverified" onView={() => {}} />)
    expect(screen.getByText('Linux')).toBeTruthy()
  })
})

describe('findings', () => {
  it('keeps blockers, open points and preferences apart, with the evidence', () => {
    render(<Findings report={{ hard_blockers: ['Must relocate', { text: 'Part-time only', evidence: '20 hours', kind: 'employment_type' }], to_verify: ['Old clearance'], preference_notes: ['Remote, as you want'] }} />)
    const hard = within(screen.getByRole('group', { name: 'Hard blockers' }))
    expect(hard.getByText('Evidence: 20 hours')).toBeTruthy(); expect(hard.getAllByText('No evidence given: check this')).toHaveLength(1); expect(hard.queryByText('Old clearance')).toBeNull()
    expect(within(screen.getByRole('group', { name: 'To verify' })).getByText('Old clearance')).toBeTruthy()
    expect(within(screen.getByRole('group', { name: 'Preferences' })).getByText('Remote, as you want')).toBeTruthy()
  })
  it('a blocker marked as lacking evidence stays, and is not drawn as a confirmed one', () => {
    render(<Findings report={{ hard_blockers: [{ text: 'No active clearance', evidence: null, evidence_missing: true }] }} />)
    expect(screen.getByText('No active clearance', { exact: false })).toBeTruthy()
    expect(screen.getByText('No evidence given: check this').style.color).toBe('var(--warn)')
    expect(screen.getByText('?').style.color).toBe('var(--warn)'); expect(screen.queryByText('!')).toBeNull()
  })
  it('draws nothing for a report without them', () => {
    expect(render(<Findings report={{ hard_blockers: [] }} />).container.textContent).toBe('')
    expect(render(<Findings report={undefined} />).container.textContent).toBe('')
  })
})

it('a custom breakdown has no made-up scale', () => {
  const { container } = render(<Breakdown breakdown={{ impact: 62 }} />)
  expect(container.textContent).toBe('impact62')
})

it('an out-of-date score names why and offers the rescore', () => {
  const onRescore = vi.fn()
  render(<Provenance meta={{ depth: 'light', run_depth: 'light', stale: ['rubric_changed'] }} hasReport={false} onRescore={onRescore} />)
  expect(screen.getByText(/the scoring instructions changed since this score/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Rescore' })); expect(onRescore).toHaveBeenCalled()
})

describe('posting details', () => {
  const facts = (job) => render(<JobFacts job={job} open onToggle={() => {}} srcLabel={(s) => s} onOpenJob={() => {}} />)
  it('says that a fact is not stated, and does not read silence into a posting without text', () => {
    facts({ description: 'text', source: 'direct', salary_state: 'unknown' })
    expect(screen.getByText('Pay not stated')).toBeTruthy()
    expect(screen.getAllByText('Not mentioned in the posting')).toHaveLength(2)
    expect(screen.getByText(/No search is on record/)).toBeTruthy()
    cleanup(); facts({ description: null })
    expect(screen.getAllByText(/text is not saved/)).toHaveLength(2)
  })
  it('shows the sentence behind a clearance and opens the job it may repeat', () => {
    const open = vi.fn()
    render(<JobFacts job={{ description: 'x', clearance: { level: 'secret', evidence: 'Must hold a Secret clearance.' }, possible_copy_of: { id: '9', title: 'Engineer', location: 'Denver' } }}
      open onToggle={() => {}} srcLabel={(s) => s} onOpenJob={open} />)
    expect(screen.getByText('“Must hold a Secret clearance.”')).toBeTruthy()
    fireEvent.click(screen.getByText('Open that job')); expect(open).toHaveBeenCalledWith('9')
  })
})
