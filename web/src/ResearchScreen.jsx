import { useEffect, useState } from 'react'
import { buildSemanticIndex, getLawSourceStatus, getParagraph, getSemanticStatus, recordLawSourceReview, searchJudgments, verifyJudgment } from './api'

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
    const verification_url = (window.prompt('Paste the official judgment/report link you checked:') || '').trim()
    if (!verification_url) return
    save({ verified: true, advocate: name, verification_url })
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
              await save({ verified: !!c.verified, advocate: c.verified_by || '', verification_url: c.verification_url, holding })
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
        <button onClick={toggleVerified} title="Verification requires an official report URL and checks for citation, holding, and paragraphs" className="rounded-lg border border-ok px-4 py-2 text-sm font-medium text-ok hover:bg-ok/10">
          {c.verified ? 'Undo verified' : 'Mark verified'}
        </button>
        {c.source_url && (
          <a href={c.source_url} target="_blank" rel="noreferrer" className="text-sm text-navy underline">
            Judgment source
          </a>
        )}
        {c.verified && c.verification_url && (
          <a href={c.verification_url} target="_blank" rel="noreferrer" className="text-sm text-ok underline">
            Checked source ({c.verified_scope || 'recorded'})
          </a>
        )}
      </div>
      {err && <p className="mt-2 text-sm text-bad">{err}</p>}
    </article>
  )
}

export default function ResearchScreen({ selected, onPick, caseFacts = null }) {
  const [q, setQ] = useState('')
  const [tag, setTag] = useState('')
  const [side, setSide] = useState('')
  const [results, setResults] = useState(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [semantic, setSemantic] = useState(null)
  const [indexError, setIndexError] = useState('')
  const [lawStatus, setLawStatus] = useState(null)
  const [lawError, setLawError] = useState('')
  const [reviewingLaw, setReviewingLaw] = useState(false)

  const refreshLawStatus = () => getLawSourceStatus().then(setLawStatus).catch((e) => setLawError(e.message))
  useEffect(() => { refreshLawStatus() }, [])

  const reviewSources = async () => {
    let advocate = (localStorage.getItem('advocate') || '').trim()
    if (!advocate) {
      advocate = (window.prompt('Advocate name for this source review:') || '').trim()
      if (!advocate) return
      localStorage.setItem('advocate', advocate)
    }
    if (!window.confirm('Record that you manually checked every listed official source today?')) return
    setReviewingLaw(true)
    setLawError('')
    try {
      await recordLawSourceReview({ source_ids: lawStatus.sources.map((s) => s.id), advocate })
      await refreshLawStatus()
    } catch (e) { setLawError(e.message) } finally { setReviewingLaw(false) }
  }

  useEffect(() => {
    let live = true
    const refresh = () => getSemanticStatus().then((s) => { if (live) setSemantic(s) }).catch(() => {})
    refresh()
    const timer = window.setInterval(refresh, 2000)
    return () => { live = false; window.clearInterval(timer) }
  }, [])

  const startSemanticIndex = async () => {
    setIndexError('')
    try {
      await buildSemanticIndex()
      setSemantic((s) => s ? { ...s, running: true, error: null } : s)
    } catch (e) {
      setIndexError(e.message)
    }
  }

  useEffect(() => {
    if (!caseFacts) return
    const query = [
      caseFacts.substance,
      caseFacts.ndps_sections ? 'NDPS bail section 37' : caseFacts.sections,
      caseFacts.chargesheet_filed === 'false' ? 'default bail' : '',
      'bail',
    ].filter(Boolean).join(' ').slice(0, 140)
    setQ(query)
    setBusy(true)
    searchJudgments({ q: query }).then(setResults).catch((e) => setErr(e.message)).finally(() => setBusy(false))
  }, [caseFacts])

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
      <details className="rounded-xl border border-line bg-card p-4">
        <summary className="cursor-pointer font-semibold text-navy">Official law source reviews {lawStatus ? `· ${lawStatus.due_count} due` : ''}</summary>
        <p className="mt-2 text-xs text-muted">Manual reminder only; the app does not detect legal updates. Review links before recording.</p>
        <ul className="mt-2 space-y-1 text-sm">{lawStatus?.sources.map((s) => <li key={s.id}><a className="underline" href={s.url} target="_blank" rel="noreferrer">{s.name}</a> — {s.reviewed_at ? `checked ${s.reviewed_at.slice(0, 10)} by ${s.reviewed_by}` : 'not reviewed'}{s.due ? ' · review due' : ''}</li>)}</ul>
        {lawError && <p className="mt-2 text-sm text-bad">{lawError}</p>}
        <button type="button" onClick={reviewSources} disabled={!lawStatus || reviewingLaw} className="mt-3 rounded-lg border border-navy px-3 py-1.5 text-sm text-navy disabled:opacity-50">{reviewingLaw ? 'Saving…' : 'I reviewed all sources'}</button>
      </details>
      <section className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-card p-4">
        <div>
          <p className="font-semibold text-navy">Search by meaning</p>
          <p className="mt-1 text-xs text-muted">
            {semantic?.ready
              ? `Local semantic + keyword search is ready (${semantic.indexed} paragraphs).`
              : semantic?.running
                ? `Building local index: ${semantic.indexed} / ${semantic.total} paragraphs.`
                : semantic?.model_available
                  ? `One-time local setup for ${semantic.total || 0} judgment paragraphs.`
                  : `Install the local embedding model: ${semantic?.model || 'nomic-embed-text'}.`}
          </p>
          {indexError && <p className="mt-1 text-xs text-bad">{indexError}</p>}
          {semantic?.error && <p className="mt-1 text-xs text-bad">{semantic.error}</p>}
        </div>
        {!semantic?.ready && <button type="button" onClick={startSemanticIndex} disabled={!semantic?.model_available || semantic?.running} className="rounded-lg bg-navy px-4 py-2 text-sm font-medium text-white disabled:opacity-50">
          {semantic?.running ? 'Indexing…' : 'Enable semantic search'}
        </button>}
      </section>
      <p className="text-xs text-muted">For a verified badge, an advocate must check the citation, holding, and relied-on paragraphs against an official .gov.in or .nic.in report and save its link.</p>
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
