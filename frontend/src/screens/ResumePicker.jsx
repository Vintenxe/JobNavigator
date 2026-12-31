// Which résumés new jobs are scored against: the choice a company and a search share.
import React from 'react'
import { Pill } from '../ui'

/** One pill per base résumé, and Persona when it has content. `selected` holds ids and 'persona'. */
export const ResumeChips = ({ resumes, personaPopulated, selected, toggle }) => (
  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5 }}>
    {resumes.map((r) => {
      const on = selected.includes(r.id)
      return <Pill key={r.id} size="sm" on={on} onClick={() => toggle(r.id)}>{r.name}</Pill>
    })}
    {personaPopulated && (() => { const on = selected.includes('persona'); return (
      <Pill size="sm" on={on} onClick={() => toggle('persona')}>Persona</Pill>
    ) })()}
  </div>
)

export const toggled = (selected, id) => (selected.includes(id) ? selected.filter((x) => x !== id) : [...selected, id])

/** The names of what is selected; a deleted résumé has none. */
export const selectedNames = (resumes, selected) => [
  ...resumes.filter((r) => selected.includes(r.id)).map((r) => r.name), ...(selected.includes('persona') ? ['Persona'] : []),
]
