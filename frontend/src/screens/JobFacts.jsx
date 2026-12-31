// What the posting states and who found it, under the open job's title: one line of known facts,
// and a panel with every fact, the sentence it was read from, and the searches that found the job.
// A fact nobody stated is shown as such. The wording is in jobFacts.js.
import React from 'react'
import { Helper, Label, Link, Rule, SectionHead } from '../ui'
import { clearanceText, closesText, dayText, employmentText, factLine, foundBy, payLabel, repeatText } from '../jobFacts'

const Quote = ({ children }) => <Helper style={{ textWrap: 'pretty', overflowWrap: 'anywhere' }}>“{children}”</Helper>
const Fact = ({ label, unknown, children }) => (
  <>
    <dt style={{ display: 'flex', alignItems: 'flex-start' }}><Label style={{ lineHeight: '18px' }}>{label}</Label></dt>
    <dd style={{ margin: 0, minWidth: 0, display: 'flex', flexDirection: 'column', gap: 1, fontSize: 12.5, lineHeight: '18px', color: unknown ? 'var(--muted)' : 'var(--text-2)' }}>{children}</dd>
  </>
)

export default function JobFacts({ job, open, onToggle, srcLabel, onOpenJob }) {
  const line = factLine(job)
  const pay = payLabel(job, { full: true })
  const finds = foundBy(job, srcLabel)
  const repeat = repeatText(job)
  // Without the posting's text, silence about a clearance or benefits says nothing.
  const silent = job.description ? 'Not mentioned in the posting' : 'Unknown: the posting’s text is not saved'
  return (
    <div data-job-facts style={{ display: 'flex', flexDirection: 'column', gap: 8, minWidth: 0, marginLeft: -4 }}>
      {repeat && (
        <span style={{ fontSize: 12.5, lineHeight: '18px', color: 'var(--text-2)' }}>
          May repeat {repeat}. <Link onClick={() => onOpenJob(job.possible_copy_of.id)} style={{ fontSize: 'inherit', lineHeight: 'inherit' }}>Open that job</Link>
        </span>
      )}
      <SectionHead boxed caret="end" open={open} onToggle={onToggle} ariaLabel={open ? 'Hide posting details' : 'Show posting details'} style={{ gap: 9, margin: '-2px -4px', minWidth: 0 }}>
        {line.length > 0 && <span style={{ minWidth: 0, color: 'var(--text-2)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }} title={line.join(' · ')}>{line.join(' · ')}</span>}
        <span style={{ flex: '0 0 auto', color: 'var(--link-ink)' }}>Posting details</span>
      </SectionHead>
      {open && (
        <div role="region" aria-label="Posting details" tabIndex={0} className="v2-scroll" style={{ maxHeight: 'min(34vh, 300px)', overflow: 'auto', paddingRight: 6 }}>
          <dl style={{ margin: 0, display: 'grid', gridTemplateColumns: 'max-content minmax(0, 1fr)', gap: '7px 18px' }}>
            <Fact label="Pay" unknown={pay.unknown}>
              {pay.text}
              {(pay.estimate || job.salary_source === 'levels_fyi') && <Helper>{pay.estimate ? `${pay.title}.` : 'As listed on Levels.fyi.'}</Helper>}
            </Fact>
            <Fact label="Employment type" unknown={!employmentText(job)}>{employmentText(job) || 'Not stated'}</Fact>
            <Fact label="Posted" unknown={!job.posted_at}>{dayText(job.posted_at) || 'Date not stated'}</Fact>
            <Fact label="Closes" unknown={!job.closes_at}>{job.closes_at ? closesText(job.closes_at).replace(/^closes /, '').replace(/^c/, 'C') : 'Date not stated'}</Fact>
            <Fact label="Clearance" unknown={!job.clearance}>
              {job.clearance ? clearanceText(job.clearance.level) : silent}
              {job.clearance?.evidence && <Quote>{job.clearance.evidence}</Quote>}
            </Fact>
            <Fact label="Benefits" unknown={!job.benefits_evidence}>{job.benefits_evidence ? <Quote>{job.benefits_evidence}</Quote> : silent}</Fact>
            <Fact label="Requisition" unknown={!job.requisition_id}>{job.requisition_id || 'Number not known'}</Fact>
            <Fact label="Found by" unknown={!finds.length}>
              {finds.length === 0 ? `No search is on record. The job came from ${srcLabel(job.source) || 'an unknown source'}.` : finds.map((f, i) => (
                <React.Fragment key={f.key}>
                  {i > 0 && <Rule style={{ margin: '4px 0' }} />}
                  <span style={{ color: 'var(--text)', fontWeight: 500, overflowWrap: 'anywhere' }}>{f.name}</span>
                  {f.terms.length > 0 && <span style={{ overflowWrap: 'anywhere' }}>{f.terms.length === 1 ? 'Term' : 'Terms'}: {f.terms.join('; ')}</span>}
                  <Helper>
                    {[f.sources.length && f.sources.join(', ') !== f.name && `on ${f.sources.join(', ')}`,
                      f.first && `first seen ${dayText(f.first)}`,
                      f.last && f.times > 1 && `last seen ${dayText(f.last)}`,
                      f.times > 1 && `${f.times} times`].filter(Boolean).join(' · ')}
                  </Helper>
                </React.Fragment>
              ))}
            </Fact>
          </dl>
        </div>
      )}
    </div>
  )
}
