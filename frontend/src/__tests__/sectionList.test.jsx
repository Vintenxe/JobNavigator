// The shared list of sections in the résumé editor and the Persona: order, names, hidden and added ones.
import React, { useState } from 'react'
import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent, within } from '@testing-library/react'
import SectionList from '../screens/SectionList'
import { makeMutators, SectionEditor } from '../screens/ResumeSections'

const DOC = {
  summary: 'S', skills: { Go: 'x', SQL: 'y' }, education: [], projects: [{ name: 'Ledger', bullets: [] }], publications: [],
  experience: [{ company: 'Acme', title: 'Engineer', bullets: ['one', 'two', 'three'] }, { company: 'Globex', title: 'Lead', bullets: [] }],
}
let doc, asked, removed
function Host({ start, changed }) {
  const [data, setData] = useState(start)
  const [open, setOpen] = useState(new Set())
  const { mutate, setField } = makeMutators(data, (d) => { doc = d; setData(d) })
  return (
    <SectionList data={data} mutate={mutate} setField={setField} open={open} changed={changed} hiddenNote="Left out of the PDF."
      onToggle={(k) => setOpen((p) => { const n = new Set(p); n.has(k) ? n.delete(k) : n.add(k); return n })}
      onRemoved={(msg, undo) => { removed = { msg, undo } }} askConfirm={(c) => { asked = c }} />
  )
}
const show = (start = DOC, props) => { doc = start; asked = removed = null; return render(<Host start={start} {...props} />) }
const button = (name) => screen.getByRole('button', { name })
const names = () => [...document.querySelectorAll('[data-section]')].map((el) => el.dataset.section)
const status = () => screen.getByRole('status').textContent

describe('SectionList', () => {
  it('lists an old document in the usual order and changes nothing by itself', () => {
    show()
    expect(names()).toEqual(['summary', 'experience', 'skills', 'education', 'projects', 'publications'])
    expect(doc).toBe(DOC)
    expect(screen.queryByText('Reset order')).toBeNull()
    expect(within(screen.getByText('Header').closest('[aria-expanded]').parentElement).queryByText('Hide')).toBeNull()   // the header stays first
  })
  it('moves by keyboard, says so, and keeps the focus on the section', () => {
    show()
    const up = button('Move Skills up')
    up.focus(); fireEvent.keyDown(up, { key: 'Enter' })
    expect(names().slice(0, 3)).toEqual(['summary', 'skills', 'experience'])
    expect(status()).toBe('Moved Skills to position 2 of 6.')
    fireEvent.keyDown(document.activeElement, { key: 'Enter' })
    expect(names()[0]).toBe('skills')
    expect(document.activeElement).toBe(button('Move Skills down'))   // at the top, only down is left
    expect(button('Move Skills up').getAttribute('aria-disabled')).toBe('true')
  })
  it('the controls do not open or close the section', () => {
    show()
    fireEvent.click(button('Hide Skills'))
    fireEvent.click(button('More for Skills'))
    expect(document.querySelector('[data-section="skills"] [aria-expanded="true"]:not([aria-haspopup])')).toBeNull()
  })
  it('hides and shows, keeping the content', () => {
    show()
    fireEvent.click(button('Hide Projects'))
    expect(doc.section_layout.find((r) => r.id === 'projects')).toEqual({ id: 'projects', hidden: true })
    expect(doc.projects).toEqual(DOC.projects)
    expect(status()).toMatch(/Projects is hidden\. Left out of the PDF\./)
    expect(screen.getByText('hidden')).toBeTruthy()
    fireEvent.click(button('Show Projects'))
    expect(screen.queryByText('hidden')).toBeNull()
  })
  it('renames with Enter, not with Escape, and gives the usual name back', () => {
    show()
    fireEvent.click(button('More for Skills')); fireEvent.click(screen.getByRole('menuitem', { name: 'Rename…' }))
    let field = screen.getByLabelText('Name of the section Skills')
    fireEvent.change(field, { target: { value: 'Nope' } }); fireEvent.keyDown(field, { key: 'Escape' })
    expect(doc).toBe(DOC)
    fireEvent.click(button('More for Skills')); fireEvent.click(screen.getByRole('menuitem', { name: 'Rename…' }))
    field = screen.getByLabelText('Name of the section Skills')
    fireEvent.change(field, { target: { value: 'Core skills' } }); fireEvent.keyDown(field, { key: 'Enter' })
    expect(doc.section_layout.find((r) => r.id === 'skills').label).toBe('Core skills')
    expect(document.activeElement).toBe(button('More for Core skills'))
    fireEvent.click(button('More for Core skills')); fireEvent.click(screen.getByRole('menuitem', { name: 'Name it “Skills” again' }))
    expect(button('More for Skills')).toBeTruthy()
  })
  it('adds a section, fills it, and deletes it only after a yes', () => {
    show()
    fireEvent.click(button('+ Add section'))
    const field = screen.getByLabelText('Name of the new section')
    fireEvent.change(field, { target: { value: 'Certifications' } }); fireEvent.keyDown(field, { key: 'Enter' })
    const id = names()[6]
    expect(doc.custom_sections).toEqual([{ id, title: 'Certifications', items: [] }])
    fireEvent.click(button('+ Entry'))
    fireEvent.change(screen.getByLabelText('Title'), { target: { value: 'CKA' } })
    fireEvent.click(button('+ Text'))
    fireEvent.click(button('Move text 2 in Certifications up'))
    expect(doc.custom_sections[0].items.map((i) => i.type)).toEqual(['text', 'entry'])
    expect(doc.custom_sections[0].items[1].title).toBe('CKA')
    fireEvent.click(button('More for Certifications')); fireEvent.click(screen.getByRole('menuitem', { name: 'Delete section…' }))
    expect(asked).toMatchObject({ title: 'Delete “Certifications”?', danger: true })
    expect(asked.body).toMatch(/2 items/)
    expect(names()).toHaveLength(7)
    React.act(() => asked.onConfirm())
    expect(names()).toHaveLength(6)
    expect(doc).not.toHaveProperty('custom_sections')
  })
  it('resets the order with an undo, content untouched', () => {
    show()
    fireEvent.click(button('Move Skills up'))
    fireEvent.click(screen.getByText('Reset order'))
    expect(doc).toEqual(DOC)
    React.act(() => removed.undo())
    expect(names().slice(0, 3)).toEqual(['summary', 'skills', 'experience'])
  })
  it('says in words what tailoring touched', () => {
    show(DOC, { changed: { experience: 'questions to answer' } })
    expect(screen.getByText('● questions to answer')).toBeTruthy()
  })
})

describe('moving inside a section', () => {
  function Section({ name }) {
    const [data, setData] = useState(DOC)
    const { mutate, setField } = makeMutators(data, (d) => { doc = d; setData(d) })
    return <SectionEditor name={name} data={data} setField={setField} mutate={mutate} />
  }
  it('a bullet moves twice with the same key, the focus following it', () => {
    render(<Section name="Experience" />)
    const up = button('Move bullet 3 of Acme up')
    up.focus(); fireEvent.keyDown(up, { key: 'Enter' })
    expect(document.activeElement).toBe(button('Move bullet 2 of Acme up'))
    fireEvent.keyDown(document.activeElement, { key: 'Enter' })
    expect(doc.experience[0].bullets).toEqual(['three', 'one', 'two'])
  })
  it('an open role stays open in its new place', () => {
    render(<Section name="Experience" />)
    fireEvent.click(button('Move role Engineer, Acme down'))
    expect(doc.experience.map((e) => e.company)).toEqual(['Globex', 'Acme'])
    expect(screen.getByLabelText('Company').value).toBe('Acme')
  })
  it('skill rows move', () => {
    render(<Section name="Skills" />)
    fireEvent.click(button('Move skill row SQL up'))
    expect(Object.keys(doc.skills)).toEqual(['SQL', 'Go'])
  })
  it('a question becomes a bullet only through the text the user writes', () => {
    const data = { experience: [{ company: 'Acme', bullets: [], suggested_bullets: ['Did you use Go?'] }] }
    const onData = vi.fn()
    const { mutate, setField } = makeMutators(data, onData)
    render(<SectionEditor name="Experience" data={data} setField={setField} mutate={mutate} />)
    fireEvent.click(button('Answer: Did you use Go?'))
    const field = screen.getByLabelText('Your own words, for a bullet under Acme')
    expect(field.value).toBe('')
    fireEvent.click(button('Add bullet'))
    expect(onData).not.toHaveBeenCalled()
    fireEvent.change(field, { target: { value: ' Wrote the billing API in Go ' } })
    fireEvent.click(button('Add bullet'))
    expect(onData.mock.calls[0][0].experience[0]).toEqual({ company: 'Acme', bullets: ['Wrote the billing API in Go'], suggested_bullets: [] })
  })
})
