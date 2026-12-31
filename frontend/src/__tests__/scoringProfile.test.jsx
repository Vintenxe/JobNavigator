// The Persona's scoring profile: "not said" is never "no", and the server's messages land at their fields.
import React, { useState } from 'react'
import { describe, it, expect } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { render, screen, fireEvent } from '@testing-library/react'
import ScoringProfile, { CERT_STATUSES, LEVELS, STATUSES, scoringCount, scoringErrors, scoringPayload } from '../screens/ScoringProfile'

const python = readFileSync(resolve(process.cwd(), '../backend/analyzer/scoring_context.py'), 'utf8')

describe('scoringPayload', () => {
  it('leaves out what was not said, and keeps a "no"', () => {
    expect(scoringPayload({ clearance: { level: '', status: undefined }, employment_types: [], availability: ' ', benefits_required: false, relocation: 'no' }))
      .toEqual({ benefits_required: false, relocation: 'no' })
    expect(scoringPayload(undefined)).toEqual({})
  })
  it('sends a certification once it has a name and a status', () => {
    expect(scoringPayload({ certifications: [{ name: 'CKA' }, { name: 'Security+', status: 'in_progress' }] })).toEqual({ certifications: [{ name: 'Security+', status: 'in_progress' }] })
  })
  it('drops blank lines from the places', () => {
    expect(scoringPayload({ relocation_places: ['Denver, CO', ' ', ''] })).toEqual({ relocation_places: ['Denver, CO'] })
  })
})
it('scoringErrors puts each message at its field, counting the rows on the screen', () => {
  const profile = { certifications: [{ name: 'half' }, { name: 'B', status: 'earned' }] }
  expect(scoringErrors('scoring_profile.clearance.level: must be one of none, secret; scoring_profile.certifications[0].date: must be a date as YYYY', profile))
    .toEqual({ 'clearance.level': 'Must be one of none, secret.', 'certifications[1].date': 'Must be a date as YYYY.' })
  expect(scoringErrors(undefined, {})).toEqual({})
})
it('every choice offered is one the server takes', () => {
  for (const [v] of [...LEVELS, ...STATUSES, ...CERT_STATUSES]) expect(python, v).toContain(`"${v}"`)
})
it('counts answers, a "not required" included', () => {
  expect(scoringCount({}).set).toBe(0)
  expect(scoringCount({ benefits_required: false, clearance: { level: 'none' } }).set).toBe(2)
})

describe('ScoringProfile', () => {
  let last
  function Host({ start, ...rest }) {
    const [p, setP] = useState(start)
    return <ScoringProfile profile={p} onChange={(n) => { last = n; setP(n) }} {...rest} />
  }
  it('starts with nothing filled in: every choice says "Not said"', () => {
    render(<Host start={{}} />)
    for (const name of ['Clearance level', 'Clearance status', 'Would you relocate?', 'Pay period', 'Benefits']) expect(screen.getByRole('button', { name }).textContent).toMatch(/^Not said/)
    for (const box of screen.getAllByRole('checkbox')) expect(box.getAttribute('aria-checked')).toBe('false')
    for (const field of screen.getAllByRole('textbox')) expect(field.value).toBe('')
  })
  it('"Not said" can be put back after an answer', () => {
    render(<Host start={{ benefits_required: false }} />)
    const b = screen.getByRole('button', { name: 'Benefits' })
    expect(b.textContent).toMatch(/^Not required/)
    fireEvent.click(b); fireEvent.click(screen.getByRole('option', { name: 'Not said' }))
    expect(scoringPayload(last)).toEqual({})
  })
  it('a new certification has no status until one is chosen', () => {
    render(<Host start={{}} />)
    fireEvent.click(screen.getByRole('button', { name: '+ Add certification' }))
    fireEvent.change(screen.getByLabelText('Name of certification 1'), { target: { value: 'CKA' } })
    expect(screen.getByText('Choose earned, in progress or planned. It is saved once you do.')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Status of CKA' })); fireEvent.click(screen.getByRole('option', { name: 'Planned' }))
    expect(scoringPayload(last).certifications).toEqual([{ name: 'CKA', status: 'planned', date: '' }])
  })
  it('marks the field the server refused', () => {
    render(<Host start={{ clearance: { confirmed_on: 'june' } }} errors={{ 'clearance.confirmed_on': 'Must be a date.' }} />)
    expect(screen.getByLabelText('Clearance last confirmed on').getAttribute('aria-invalid')).toBe('true')
    expect(screen.getAllByRole('alert').map((e) => e.textContent)).toEqual(['Not saved. Fix the marked field, and it saves again.', 'Must be a date.'])
  })
})
