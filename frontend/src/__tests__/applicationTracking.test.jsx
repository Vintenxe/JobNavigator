import React from 'react'
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, act, waitFor, cleanup } from '@testing-library/react'

vi.mock('../api', () => ({ default: { get: vi.fn(), post: vi.fn(), patch: vi.fn() } }))
import { MemoryRouter } from 'react-router-dom'
import api from '../api'
import { NextStep, Preparation, SentFiles } from '../screens/ApplicationTracking'
import Applications from '../screens/Applications'
import { daysUntil, dueFilter, dueOf, isOverdue } from '../screens/applicationDue'

const NOW = new Date(2027, 0, 10, 23, 30)
const app = (o) => ({ id: 'a1', job_id: 'j1', status: 'applied', ...o })

describe('due dates in words', () => {
  it('counts calendar days, late in the evening too', () => {
    expect([daysUntil('2027-01-09', NOW), daysUntil('2027-01-10', NOW), daysUntil('2027-01-11', NOW), daysUntil('', NOW)]).toEqual([-1, 0, 1, null])
    expect(daysUntil('2027-03-29', new Date(2027, 2, 27))).toBe(2)     // across a clock change
  })
  it('names overdue, today, tomorrow and later', () => {
    const text = (d) => dueOf(app({ next_action_date: d }), NOW)?.text
    expect(text('2027-01-09')).toBe('Overdue 1 day')
    expect(text('2027-01-01')).toBe('Overdue 9 days')
    expect(text('2027-01-10')).toBe('Due today')
    expect(text('2027-01-11')).toBe('Due tomorrow')
    expect(text('2027-01-20')).toMatch(/^Due /)
    expect(text(null)).toBeUndefined()
  })
  it('a rejected application is never overdue', () => {
    expect(isOverdue(app({ status: 'rejected', next_action_date: '2027-01-01' }), NOW)).toBe(false)
    expect(dueOf(app({ status: 'rejected', next_action_date: '2027-01-01' }), NOW)).toBeNull()
  })
  it('filters', () => {
    const rows = [app({ id: 1, next_action_date: '2027-01-01' }), app({ id: 2, next_action_date: '2027-01-17' }), app({ id: 3, next_action_date: '2027-01-18' }),
      app({ id: 4 }), app({ id: 5, next_action: 'Call' }), app({ id: 6, status: 'rejected' })]
    const ids = (f) => rows.filter(dueFilter(f, NOW)).map((r) => r.id)
    expect([ids('overdue'), ids('week'), ids('none')]).toEqual([[1], [2], [4]])
  })
})

describe('next action', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())
  const setup = (o) => { const onPatch = vi.fn(), pushToast = vi.fn(); const r = render(<NextStep app={app(o)} onPatch={onPatch} pushToast={pushToast} />); return { onPatch, pushToast, ...r } }

  it('saves once on Enter and not again on blur', () => {
    const { onPatch } = setup()
    const box = screen.getByLabelText('Next action', { selector: 'input' })
    fireEvent.change(box, { target: { value: ' Call Sam ' } }); fireEvent.keyDown(box, { key: 'Enter' }); fireEvent.blur(box)
    act(() => vi.advanceTimersByTime(2000))
    expect(onPatch.mock.calls).toEqual([[{ next_action: 'Call Sam' }]])
  })
  it('does not save a year that is still being typed', () => {
    const { onPatch } = setup()
    const box = screen.getByLabelText('Due date of the next action')
    fireEvent.change(box, { target: { value: '0020-02-01' } }); act(() => vi.advanceTimersByTime(2000))
    expect(onPatch).not.toHaveBeenCalled()
    fireEvent.change(box, { target: { value: '2027-02-01' } }); fireEvent.blur(box)
    expect(onPatch).toHaveBeenCalledWith({ next_action_date: '2027-02-01' })
  })
  it('clears the date with null, and saves what is pending when another application opens', () => {
    const { onPatch, unmount } = setup({ next_action_date: '2027-02-01' })
    fireEvent.change(screen.getByLabelText('Due date of the next action'), { target: { value: '' } })
    unmount()
    expect(onPatch).toHaveBeenCalledWith({ next_action_date: null })
  })
  it('Mark done can be undone', () => {
    const { onPatch, pushToast } = setup({ next_action: 'Call', next_action_date: '2027-02-01' })
    fireEvent.click(screen.getByText('Mark done'))
    expect(onPatch).toHaveBeenLastCalledWith({ next_action: null, next_action_date: null })
    pushToast.mock.calls[0][0].onAction()
    expect(onPatch).toHaveBeenLastCalledWith({ next_action: 'Call', next_action_date: '2027-02-01' })
  })
})

// On the real screen: patch() is what reports a failure and reads the stored rows again.
describe('a next action the server did not take', () => {
  const row = app({ title: 'Engineer', company: 'Acme', next_action: null, next_action_date: null, status_transitions: [] })
  const wait = (ms = 20) => act(() => new Promise((r) => setTimeout(r, ms)))
  const answers = []
  const open = async () => {
    answers.length = 0
    api.get.mockImplementation(async (url) => ({ data: url === '/applications' ? { applications: [row], total: 1 } : [] }))
    api.patch.mockReset().mockImplementation((url, body) => new Promise((ok, no) => answers.push({ body, ok: (more) => ok({ data: { ...row, ...body, ...more } }), fail: () => no(new Error('502')) })))
    render(<MemoryRouter><Applications /></MemoryRouter>)
    return { box: await screen.findByLabelText('Next action', { selector: 'input' }), date: screen.getByLabelText('Due date of the next action') }
  }
  const type = (el, value) => { fireEvent.change(el, { target: { value } }); fireEvent.blur(el) }
  const answer = async (i, how) => { answers[i][how](); await wait() }
  const TOAST = /Could not save that change/

  it('stays in the box, is reported, and goes again on the next blur', async () => {
    const { box } = await open()
    type(box, 'Call Jane'); await answer(0, 'fail')
    expect(document.body.textContent).toMatch(TOAST)
    expect(box.value).toBe('Call Jane')
    fireEvent.blur(box)
    expect(answers.map((a) => a.body)).toEqual([{ next_action: 'Call Jane' }, { next_action: 'Call Jane' }])
  })
  it('the same behind a newer save of the date, whichever is answered first', async () => {
    for (const order of [[[0, 'fail'], [1, 'ok']], [[1, 'ok'], [0, 'fail']]]) {
      const { box, date } = await open()
      type(box, 'Call Jane'); type(date, '2027-02-01')
      for (const [i, how] of order) await answer(i, how)
      expect(document.body.textContent).toMatch(TOAST)
      expect(box.value).toBe('Call Jane')
      expect(date.value).toBe('2027-02-01')
      cleanup()
    }
  })
  it('an older text is not sent again once a newer one is stored', async () => {
    const { box } = await open()
    type(box, 'Old'); type(box, 'New')
    await answer(1, 'ok'); await answer(0, 'fail')
    fireEvent.blur(box); cleanup()
    expect(answers.map((a) => a.body.next_action)).toEqual(['Old', 'New'])
  })
  it('Mark done empties the box while a save is still unanswered', async () => {
    const { box } = await open()
    type(box, 'Call Jane')
    fireEvent.click(screen.getByText('Mark done'))
    expect(box.value).toBe('')
    await answer(1, 'ok'); await answer(0, 'fail')
    fireEvent.blur(box)
    expect(box.value).toBe('')
    expect(answers).toHaveLength(2)
    fireEvent.click(screen.getByText('Undo'))
    expect(box.value).toBe('Call Jane')
  })
})

it('the checklist adds, ticks and removes', () => {
  const onPatch = vi.fn()
  render(<Preparation app={app({ checklist: [{ text: 'CV', done: false }] })} onPatch={onPatch} />)
  fireEvent.click(screen.getByRole('checkbox', { name: 'CV' }))
  expect(onPatch).toHaveBeenLastCalledWith({ checklist: [{ text: 'CV', done: true }] })
  const box = screen.getByLabelText('New preparation step')
  fireEvent.change(box, { target: { value: 'Call' } }); fireEvent.keyDown(box, { key: 'Enter' })
  expect(onPatch).toHaveBeenLastCalledWith({ checklist: [{ text: 'CV', done: false }, { text: 'Call', done: false }] })
  expect(box.value).toBe('')
  fireEvent.click(screen.getByTitle('Remove CV'))
  expect(onPatch).toHaveBeenLastCalledWith({ checklist: [] })
})

it('a sent résumé is picked from the bases and this job’s own copies', async () => {
  api.get.mockResolvedValue({ data: [{ id: 'b', name: 'Base', is_base: true }, { id: 't', name: 'For Acme', is_base: false, job_id: 'j1' }, { id: 'x', name: 'For another', is_base: false, job_id: 'j2' }] })
  const onRecord = vi.fn().mockResolvedValue(true)
  render(<SentFiles app={app({ tailored_resume_id: 't' })} onRecord={onRecord} pushToast={vi.fn()} />)
  fireEvent.click(screen.getByText('Record the résumé you sent'))
  await screen.findByLabelText('Résumé you sent')
  fireEvent.click(screen.getByLabelText('Résumé you sent'))
  expect(screen.queryByText('For another')).toBeNull()
  fireEvent.click(screen.getByText('Record'))
  await waitFor(() => expect(onRecord).toHaveBeenCalledWith('t'))
  await waitFor(() => expect(screen.queryByLabelText('Résumé you sent')).toBeNull())
})
