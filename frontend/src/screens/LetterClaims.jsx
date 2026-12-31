import React from 'react'
import { Button, Heading, Helper, Label, Notice } from '../ui'
import { openClaims } from '../letterClaims'

// The sentence with its claims marked; one that lies inside another is marked with it.
function Marked({ text, claims }) {
  const out = []
  let done = 0
  for (const c of claims) {
    const end = c.at + c.text.length
    if (end <= done) continue
    const from = Math.max(c.at, done)
    out.push(text.slice(done, from), <strong key={from} style={{ fontWeight: 600, color: 'var(--text)' }}>{text.slice(from, end)}</strong>)
    done = end
  }
  return <>{out}{text.slice(done)}</>
}

// 'Check these before you send it': what the letter claims and nothing shows. The letter is never changed
// from here. A claim goes when its words are gone from the text, or when the user says it is checked.
export default function LetterClaims({ data, onChecked }) {
  const rows = openClaims(data)
  if (!rows.length) return null
  return (
    <section aria-label="Check these before you send it">
      <Notice>
        <Heading size={15}>Check these before you send it</Heading>
        <Helper style={{ textWrap: 'pretty' }}>The AI wrote these, and neither your résumé nor your notes show them. Change the text, or mark what is true as checked.</Helper>
        {rows.map((row) => (
          <div key={`${row.paragraph} ${row.text}`} style={{ display: 'flex', flexDirection: 'column', gap: 5, marginTop: 9, paddingTop: 9, borderTop: '1px solid var(--line)' }}>
            <Label>Paragraph {row.paragraph}</Label>
            <span style={{ fontSize: 12.5, lineHeight: '19px', color: 'var(--text-2)', overflowWrap: 'anywhere' }}><Marked text={row.text} claims={row.claims} /></span>
            <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: 5 }}>
              {row.claims.map((c) => (
                <li key={c.index} style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                  <Helper style={{ flex: 1, minWidth: 0, overflowWrap: 'anywhere' }}>{c.reason ? `${c.reason}.` : c.text}</Helper>
                  <Button size="xs" variant="secondary" ariaLabel={`Checked: ${c.text}`} onClick={() => onChecked(c.index)}>Checked</Button>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </Notice>
    </section>
  )
}
