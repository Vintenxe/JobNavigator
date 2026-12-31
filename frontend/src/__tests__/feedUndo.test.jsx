// Undo of a skipped job that a filter had ignored: the reason goes back with the status, else the
// job would be the user's own "ignored" and no other search could bring it to the feed.
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import JobFeed from '../screens/JobFeed'

vi.mock('../api', () => ({
  default: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() },
}))
const api = (await import('../api')).default

const job = (id, over = {}) => ({ id, title: `Engineer ${id}`, company: 'Acme', url: `https://acme.test/${id}`, status: 'ignored', saved: false, seen: true, cv_scores: {}, ...over })
const JOBS = [job('j1'), job('j2', { status: 'new' })]

const renderFeed = async () => {
  api.get.mockImplementation((path) => Promise.resolve({
    data: path === '/jobs' ? { jobs: JOBS, total: JOBS.length }
      : JOBS.find((j) => path === `/jobs/${j.id}`) || (/settings|persona|facets|feed-stats|in-flight|finished|unscored/.test(path) ? {} : []),
  }))
  render(<MemoryRouter initialEntries={['/jobs?status=ignored']}><JobFeed /></MemoryRouter>)
  await screen.findAllByText('Engineer j1')
}

describe('Undo in the job feed', () => {
  beforeEach(() => { vi.clearAllMocks(); localStorage.clear(); sessionStorage.clear(); Element.prototype.scrollIntoView = () => {} })

  it('sends the filter\'s reason back with one job', async () => {
    api.patch.mockResolvedValue({ data: { ...JOBS[0], status: 'skip', previous: { status: 'ignored', ignored_reason: 'filter' } } })
    await renderFeed()
    fireEvent.click(screen.getAllByText('Engineer j1')[0])
    fireEvent.keyDown(window, { key: 'x' })
    fireEvent.click(await screen.findByText('Undo'))
    await waitFor(() => expect(api.patch).toHaveBeenLastCalledWith('/jobs/j1', { status: 'ignored', saved: false, ignored_reason: 'filter' }))
  })
  it('sends each job of a batch its own', async () => {
    api.post.mockResolvedValue({ data: { updated: 2, not_found: [], previous: { j1: { status: 'ignored', ignored_reason: 'filter' }, j2: { status: 'new' } } } })
    await renderFeed()
    for (const id of ['j1', 'j2']) fireEvent.click(screen.getAllByText(`Engineer ${id}`)[0], { ctrlKey: true })
    fireEvent.click(await screen.findByText('Skip', { selector: '.v2-onrail' }))
    fireEvent.click(await screen.findByText('Undo'))
    await waitFor(() => expect(api.post.mock.calls.filter(([path]) => path === '/jobs/bulk-update').slice(1).map(([, body]) => body)).toEqual([
      { job_ids: ['j1'], updates: { status: 'ignored', saved: false, ignored_reason: 'filter' } },
      { job_ids: ['j2'], updates: { status: 'new', saved: false } },
    ]))
  })
})
