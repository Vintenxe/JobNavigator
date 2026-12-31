// Importing a JSON backup, and the earlier versions of one résumé.
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'

const get = vi.fn(), post = vi.fn(), patch = vi.fn()
vi.mock('../api', () => ({ default: { get: (...a) => get(...a), post: (...a) => post(...a), patch: (...a) => patch(...a) } }))
import ImportBackup from '../screens/ResumeImport'
import VersionsModal from '../screens/ResumeVersions'
import Resumes from '../screens/Resumes'
import { MemoryRouter } from 'react-router-dom'

beforeEach(() => { get.mockReset(); post.mockReset(); patch.mockReset() })
const file = (text, name = 'b.json') => Object.assign(new File([text], name), { text: () => Promise.resolve(text) })
const choose = (f) => fireEvent.change(screen.getByLabelText('Backup file'), { target: { files: [f] } })
const row = (extra) => ({ index: 0, name: 'Base', is_base: true, sections: 1, versions: 2, warnings: [], errors: [], ...extra })

describe('ImportBackup', () => {
  it('checks first, shows the warnings, and creates only after a yes', async () => {
    post.mockResolvedValueOnce({ data: { ok: true, resumes: [row({ warnings: ['Its job is not in this account'] })] } })
      .mockResolvedValueOnce({ data: { ok: true, created: 1, resumes: [row({ id: 'n1' })] } })
    const onDone = vi.fn()
    render(<ImportBackup onClose={() => {}} onDone={onDone} />)
    choose(file('{"format":"x"}'))
    await screen.findByText('Note: Its job is not in this account.')
    expect(post.mock.calls).toEqual([['/resumes/import', { document: { format: 'x' }, dry_run: true }]])
    expect(screen.getByText('1 added section · 2 earlier versions')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Import 1 résumé' }))
    await waitFor(() => expect(onDone).toHaveBeenCalled())
    expect(post.mock.calls[1]).toEqual(['/resumes/import', { document: { format: 'x' }, dry_run: false }])
  })
  it('a résumé that cannot be read stops the import', async () => {
    post.mockResolvedValue({ data: { ok: false, resumes: [row(), row({ index: 1, name: 'Bad', errors: ['The résumé has no name'] })] } })
    render(<ImportBackup onClose={() => {}} onDone={() => {}} />)
    choose(file('{}'))
    await screen.findByText('Cannot be imported: The résumé has no name')
    expect(screen.getByRole('button', { name: 'Import 2 résumés' }).getAttribute('aria-disabled')).toBe('true')
    expect(screen.getByRole('status').textContent).toMatch(/1 of 2 résumés cannot be read/)
  })
  it('says what is wrong with a file that is not a backup', async () => {
    render(<ImportBackup onClose={() => {}} onDone={() => {}} />)
    choose(file('hello'))
    expect((await screen.findByRole('alert')).textContent).toMatch(/not a JSON backup/)
    expect(post).not.toHaveBeenCalled()
    post.mockRejectedValue({ response: { data: { detail: 'This is not a JobNavigator résumé backup' } } })
    choose(file('{}'))
    await waitFor(() => expect(screen.getByRole('alert').textContent).toBe('This is not a JobNavigator résumé backup.'))
  })
})

describe('Back up all résumés', () => {
  const file = { data: new Blob(['{}']), headers: { 'content-disposition': 'attachment; filename="jobnavigator-resumes-2027-01-02.json"' } }
  const refusal = (detail) => ({ response: { status: 400, data: new Blob([JSON.stringify({ detail })]) } })
  const open = async (bases, ...exports) => {
    get.mockImplementation(async (url) => {
      if (url !== '/resumes/export') return { data: url === '/resumes/shelf' ? { bases, total_copies: 0, archived: [] } : [] }
      const next = exports.shift(); if (next.response) throw next; return next
    })
    render(<MemoryRouter><Resumes /></MemoryRouter>)
    await screen.findByText(bases.length ? 'Base' : /No base résumés yet/)
    fireEvent.click(screen.getByText('+ New résumé'))
  }
  const asked = () => get.mock.calls.filter((c) => c[0] === '/resumes/export').map((c) => c[1].params)
  const BASE = [{ id: 'r1', name: 'Base', copy_count: 0, copies: [] }]
  let names
  beforeEach(() => {
    names = []
    URL.createObjectURL = () => 'blob:x'; URL.revokeObjectURL = () => {}
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function () { names.push(this.download) })
  })
  it('downloads every résumé with its versions', async () => {
    await open(BASE, file)
    fireEvent.click(screen.getByText('Back up all résumés'))
    await screen.findByText('Backup downloaded')
    expect(asked()).toEqual([{ versions: true }])
    expect(names).toEqual(['jobnavigator-resumes-2027-01-02.json'])
  })
  it('leaves the versions out, and says so, when they make it too large', async () => {
    await open(BASE, refusal('This backup would be over 10 MB'), file)
    fireEvent.click(screen.getByText('Back up all résumés'))
    await screen.findByText(/^Backup downloaded without the earlier versions/)
    expect(asked()).toEqual([{ versions: true }, { versions: false }])
  })
  it('shows why the server made none', async () => {
    await open(BASE, refusal('A backup holds 100 résumés at most'), refusal('A backup holds 100 résumés at most'))
    fireEvent.click(screen.getByText('Back up all résumés'))
    await screen.findByText('Could not download the backup. A backup holds 100 résumés at most')
    expect(names).toEqual([])
  })
  it('is not offered with nothing to back up', async () => {
    await open([])
    expect(screen.getByText('Import a backup…')).toBeTruthy()
    expect(screen.queryByText('Back up all résumés')).toBeNull()
  })
})

describe('VersionsModal', () => {
  const V = [{ id: 'v2', reason: 'review', template: 'inter', created_at: '2026-01-02T10:00:00Z' }, { id: 'v1', reason: 'my own words', template: 'gone', created_at: '2026-01-01T10:00:00Z' }]
  const props = { id: 'r1', templates: [{ id: 'inter', name: 'Swiss Minimal' }], onClose: () => {} }
  it('lists why each was kept, and puts one back after the last edit is stored', async () => {
    const order = []
    get.mockResolvedValue({ data: V })
    post.mockImplementation(async () => { order.push('restore'); return { data: { id: 'r1' } } })
    const onRestored = vi.fn()
    render(<VersionsModal {...props} onRestored={onRestored} beforeAction={async () => { order.push('save'); return true }} />)
    await screen.findByText('Before a tailoring review was applied')
    expect(screen.getByText('my own words')).toBeTruthy()
    fireEvent.click(screen.getAllByText('Put back')[1])
    await waitFor(() => expect(onRestored).toHaveBeenCalledWith({ id: 'r1' }))
    expect(post).toHaveBeenCalledWith('/resumes/r1/versions/v1/restore')
    expect(order).toEqual(['save', 'restore'])
  })
  it('restores nothing while the last edit is not saved', async () => {
    get.mockResolvedValue({ data: V })
    render(<VersionsModal {...props} onRestored={() => {}} beforeAction={async () => false} />)
    fireEvent.click((await screen.findAllByText('Put back'))[0])
    await screen.findByText('Your last edit is not saved yet. Try again once it is.')
    expect(post).not.toHaveBeenCalled()
  })
  it('keeps the present version on request', async () => {
    get.mockResolvedValueOnce({ data: [] }).mockResolvedValueOnce({ data: [{ id: 'v3', reason: 'edit' }] })
    patch.mockResolvedValue({})
    render(<VersionsModal {...props} onRestored={() => {}} />)
    await screen.findByText(/No earlier versions yet/)
    fireEvent.click(screen.getByText('Keep the present version'))
    await screen.findByText('Kept by you')
    expect(patch).toHaveBeenCalledWith('/resumes/r1', { snapshot: true, reason: 'edit' })
  })
})
