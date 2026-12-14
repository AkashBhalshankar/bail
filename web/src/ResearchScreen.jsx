import { useState } from 'react'
import { getParagraph, searchJudgments, verifyJudgment } from './api'

const field = 'w-full rounded-lg border border-line bg-white px-3 py-2'
const CHIPS = [
  ['ndps', 'NDPS'],
  ['s37', 's.37'],
  ['prolonged', 'Prolonged custody'],
  ['s67', 's.67'],
  ['default', 'Default bail'],
  ['anticipatory', 'Anticipatory'],
  ['art21', 'Art. 21'],
]
const EXAMPLES = ['section 37 prolonged custody', 'Tofan Singh section 67 statement', 'default bail charge sheet', 'anticipatory bail no time limit']

// FTS marks hits with control characters \u0001 ... \u0002
function Snippet({ text }) {
  const out = []
  text.split('\u0001').forEach((chunk, i) => {
    if (i === 0) return out.push(<span key={i}>{chunk}</span>)
    const [hit, rest = ''] = chunk.split('\u0002')
    out.push(
      <mark key={i} className="rounded bg-gold/30 px-0.5 text-ink">
        {hit}
      </mark>,
      <span key={`${i}r`}>{rest}</span>,
    )
  })
  return out
}

function Para({ caseId, p }) {
  const [full, setFull] = useState(null)
  const [err, setErr] = useState('')
  const toggle = async () => {
    if (full !== null) return setFull(null)
    try {
      setFull(await getParagraph(caseId, p.para_no))
    } catch (e) {
      setErr(e.message)
    }
  }
  return (
    <div className="rounded-lg bg-white p-3 text-sm leading-6">
      <button onClick={toggle} className="mr-2 rounded bg-navy/10 px-2 py-0.5 text-xs font-semibold text-navy">
        {p.para_no === 0 ? 'Header' : `Para ${p.para_no}`}
      </button>
      {full !== null ? <span className="font-serif">{full}</span> : <span className="font-serif"><Snippet text={p.snippet} /></span>}
      {err && <span className="ml-2 text-bad">{err}</span>}
      <button onClick={toggle} className="ml-2 text-xs text-muted underline">
        {full !== null ? 'less' : 'full paragraph'}
      </button>
    </div>
  )
}

function Card({ c, picked, onPick, onChange }) {
  const cite = c.citation_alt || c.citation
  const [editing, setEditing] = useState(false)
  const [holding, setHolding] = useState(c.holding || '')
  const [err, setErr] = useState('')

  const save = async (body) => {
    setErr('')
    try {
      onChange({ ...c, ...(await verifyJudgment({ id: c.id, ...body })) })
    } catch (e) {
      setErr(e.message)
    }
  }
  const toggleVerified = () => {
    if (c.verified) return save({ verified: false })
    let name = localStorage.getItem('advocate') || ''
    if (!name) {
      name = (window.prompt('Your name, as the advocate who checked this against the official report:') || '').trim()
      if (!name) return
      localStorage.setItem('advocate', name)
    }
    save({ verified: true, advocate: name })
  }

  return (
    <article className="rounded-xl border border-line bg-card p-5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 className="font-serif text-lg leading-snug text-navy">{c.name}</h3>
          <p className="mt-1 text-sm text-muted">{[cite, c.court, c.date].filter(Boolean).join(' · ')}</p>
        </div>
        <span
          className={`shrink-0 rounded-full px-2 py-0.5 text-xs font-semibold ${
            c.verified ? 'bg-ok/15 text-ok' : 'bg-warn/15 text-warn'
          }`}
          title={c.verified ? `Checked by ${c.verified_by} on ${c.verified_at}` : 'Not yet checked against the official report'}
        >
          {c.verified ? `Verified by ${c.verified_by}` : 'Verify'}
        </span>
      </div>
      <div className="mt-2 flex flex-wrap gap-1.5">
        {c.tags.map((t) => (
          <span key={t} className="rounded-full bg-line px-2 py-0.5 text-xs text-ink">
            {t}
          </span>
        ))}
        {c.side && (
          <span className="rounded-full bg-navy/10 px-2 py-0.5 text-xs text-navy" title="Guessed from the outcome. Verify.">
            {c.side} side (guess)
          </span>
        )}
      </div>
      {editing ? (
        <div className="mt-3 flex gap-2">
          <input
            className="w-full rounded-lg border border-line bg-white px-3 py-1 text-sm"
            maxLength={300}
            value={holding}
            onChange={(e) => setHolding(e.target.value)}
            placeholder="One line: what this case is cited for, in your words"
          />
          <button
            className="rounded-lg bg-navy px-3 text-sm text-white"
            onClick={async () => {
              await save({ verified: !!c.verified, advocate: c.verified_by || '', holding })
              setEditing(false)
            }}
          >
            Save
          </button>
        </div>
      ) : (
        <p className="mt-3 text-sm italic text-muted">
          {c.holding || 'No proposition set.'}{' '}
          <button className="not-italic text-navy underline" onClick={() => setEditing(true)}>
            edit
          </button>
        </p>
      )}
      <div className="mt-3 space-y-2">
        {c.paragraphs.map((p) => (
          <Para key={p.para_no} caseId={c.id} p={p} />
        ))}
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-4">
        <button
          onClick={() => onPick(c)}
          className={`rounded-lg px-4 py-2 text-sm font-medium ${
            picked ? 'bg-gold text-white' : 'border border-gold text-gold hover:bg-gold/10'
          }`}
        >
          {picked ? 'Selected for petition' : 'Use in petition'}
        </button>
        <button onClick={toggleVerified} className="rounded-lg border border-ok px-4 py-2 text-sm font-medium text-ok hover:bg-ok/10">
          {c.verified ? 'Undo verified' : 'Mark verified'}
        </button>
        {c.source_url && (
          <a href={c.source_url} target="_blank" rel="noreferrer" className="text-sm text-navy underline">
            Full judgment (PDF)
          </a>
        )}
      </div>
      {err && <p className="mt-2 text-sm text-bad">{err}</p>}
    </article>
  )
}

export default function ResearchScreen({ selected, onPick }) {
  const [q, setQ] = useState('')
  const [tag, setTag] = useState('')
  const [side, setSide] = useState('')
  const [results, setResults] = useState(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  const run = async (next = {}) => {
    const query = (next.q ?? q).trim()
    if (query.length < 2) return
    const t = next.tag ?? tag
    const s = next.side ?? side
    setBusy(true)
    setErr('')
    try {
      setResults(await searchJudgments({ q: query, tag: t, side: s }))
    } catch (e) {
      setErr(e.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="mx-auto max-w-4xl space-y-4 p-6 pb-28">
      <form
        onSubmit={(e) => {
          e.preventDefault()
          run()
        }}
        className="flex gap-2"
      >
        <input
          className={field}
          placeholder="Search judgments, e.g. section 37 prolonged custody"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
        <button className="rounded-lg bg-navy px-5 text-sm font-medium text-white disabled:opacity-50" disabled={busy}>
          Search
        </button>
      </form>

      <div className="flex flex-wrap items-center gap-2">
        {CHIPS.map(([id, label]) => (
          <button
            key={id}
            onClick={() => {
              const n = tag === id ? '' : id
              setTag(n)
              run({ tag: n })
            }}
            className={`rounded-full border px-3 py-1 text-sm ${
              tag === id ? 'border-gold bg-gold text-white' : 'border-line bg-card hover:border-gold'
            }`}
          >
            {label}
          </button>
        ))}
        <select
          className="ml-auto rounded-lg border border-line bg-white px-2 py-1 text-sm"
          value={side}
          onChange={(e) => {
            setSide(e.target.value)
            run({ side: e.target.value })
          }}
        >
          <option value="">Any side</option>
          <option value="accused">Accused side</option>
          <option value="prosecution">Prosecution side</option>
        </select>
      </div>

      {err && <p className="rounded-lg bg-bad/10 px-3 py-2 text-bad">{err}</p>}

      {results === null && (
        <div className="rounded-xl border border-line bg-card p-5 text-sm text-muted">
          <p>Search the local judgment library. Try:</p>
          <div className="mt-2 flex flex-wrap gap-2">
            {EXAMPLES.map((x) => (
              <button
                key={x}
                className="rounded-lg border border-line bg-white px-3 py-1 text-ink hover:border-gold"
                onClick={() => {
                  setQ(x)
                  run({ q: x })
                }}
              >
                {x}
              </button>
            ))}
          </div>
        </div>
      )}
      {results && results.length === 0 && <p className="text-muted">No judgments found. Try fewer words.</p>}
      {results?.map((c) => (
        <Card
          key={c.id}
          c={c}
          picked={selected.some((s) => s.id === c.id)}
          onPick={onPick}
          onChange={(n) => setResults((rs) => rs.map((r) => (r.id === n.id ? { ...r, ...n } : r)))}
        />
      ))}
    </main>
  )
}
