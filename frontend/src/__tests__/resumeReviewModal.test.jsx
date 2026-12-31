import React, { useState } from 'react'
import { it, expect, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { ReviewModal } from '../screens/ResumeReview'
import { applyReview, computeChanges } from '../resumeReview'

const BASE = { summary: 'old words', experience: [{ company: 'Acme', bullets: ['a', 'b'] }], skills: {} }
const COPY = {
  summary: 'new words', skills: {}, experience: [{ company: 'Acme', bullets: ['a'], suggested_bullets: ['Did you lead a team?', 'Unverified: Saved $2M'] }],
  _tailor_review: [{ where: 'Skills', proposed: 'Rust', kept: null, reason: 'Rust is not in the résumé or your notes' }],
}
function Host({ onApply }) {
  const [choices, setChoices] = useState({ declined: {}, answers: {} })
  return <ReviewModal changes={computeChanges(BASE, COPY)} choices={choices} onChoices={setChoices} onClose={() => {}} onApply={() => onApply(applyReview(BASE, COPY, choices))} />
}
const press = (name) => fireEvent.click(screen.getByRole('button', { name }))

it('lists changes, removed text, questions and what was not used with its reason', () => {
  render(<Host onApply={vi.fn()} />)
  expect(screen.getByText('left out')).toBeTruthy()
  expect(screen.getByText('unverified')).toBeTruthy()
  expect(screen.getByText('Saved $2M')).toBeTruthy()
  expect(screen.getByText('Rust is not in the résumé or your notes.')).toBeTruthy()
  expect(screen.getByRole('status').textContent).toBe('2 changes kept · 0 of 2 questions answered')
})
it('finishing without answers adds nothing', () => {
  const onApply = vi.fn()
  render(<Host onApply={onApply} />)
  press('Done reviewing')
  expect(onApply).toHaveBeenCalledWith({ summary: 'new words', skills: {}, experience: [{ company: 'Acme', bullets: ['a'] }] })
})
it('declines, puts back and answers', () => {
  const onApply = vi.fn()
  render(<Host onApply={onApply} />)
  press('Decline: Summary'); press('Put back: Experience · Acme · bullet'); press('Answer: Did you lead a team?')
  const field = screen.getByLabelText('Your own words, for a bullet under Acme')
  expect(field.value).toBe('')
  fireEvent.change(field, { target: { value: 'Led three people' } })
  expect(screen.getByRole('status').textContent).toBe('2 of 2 changes declined · 1 of 2 questions answered')
  press('Done reviewing')
  expect(onApply).toHaveBeenCalledWith({ summary: 'old words', skills: {}, experience: [{ company: 'Acme', bullets: ['a', 'b', 'Led three people'] }] })
})
