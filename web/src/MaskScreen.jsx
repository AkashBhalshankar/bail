import { useEffect, useState } from 'react'
import { applyMask, detectPII, extractFacts, listCases, saveCase, unmaskText, uploadDoc } from './api'

const field = 'w-full rounded-lg border border-line bg-white px-3 py-2'
const btn = 'rounded-lg bg-navy px-4 py-2 text-sm font-medium text-white disabled:opacity-50'

// literal class names so Tailwind keeps them
const KIND_STYLE = {
  ACCUSED: 'bg-bad/20 text-bad',
  VICTIM: 'bg-warn/20 text-warn',
  COMPLAINANT: 'bg-navy/15 text-navy',
  WITNESS: 'bg-gold/25 text-ink',
  PERSON: 'bg-ink/10 text-ink',
  ADDRESS: 'bg-ok/20 text-ok',
  PLACE: 'bg-ok/20 text-ok',
}
const styleFor = (k) => KIND_STYLE[k] || 'bg-navy/15 text-navy'
const MANUAL_KINDS = ['PERSON', 'ACCUSED', 'VICTIM', 'COMPLAINANT', 'WITNESS', 'ADDRESS', 'PLACE', 'PHONE']

const SAMPLE =
  'Raju Kumar S/o Venkat Rao, R/o H.No 4-5-6, Miyapur Colony, Hyderabad, aged 30 years, was arrested near Miyapur X Road on 14/02/2026 with 3 kg ganja. Complainant Mahesh Reddy, phone 9876543210. Section 20(b)(ii)(B) NDPS.'

function Highlighted({ text, hits, rejected, onToggle }) {
  const parts = []
  let pos = 0
  hits.forEach((h) => {
    parts.push(text.slice(pos, h.start))
    const off = rejected.has(h.id)
    parts.push(
      <button
        key={h.id}
        onClick={() => onToggle(h.id)}
        title={`${h.kind}. Click to ${off ? 'accept' : 'reject'}`}
        className={`rounded px-0.5 ${off ? 'bg-line text-muted line-through' : styleFor(h.kind)}`}
      >
        {text.slice(h.start, h.end)}
        <sup className="ml-0.5 text-[10px] font-semibold no-underline">{h.kind}</sup>
      </button>,
    )
    pos = h.end
  })
  parts.push(text.slice(pos))
  return <>{parts}</>
}

const FACT_LABEL = {
  crime_no: 'Crime no.',
  crime_year: 'Year',
  police_station: 'Police station',
  sections: 'Sections',
  ndps_sections: 'NDPS sections',
  substance: 'Substance',
  grams: 'Quantity (grams)',
  arrest_date: 'Arrest date',
  age: 'Age',
  occupation: 'Occupation',
  relation: 'Relation',
  accused_no: 'Accused no.',
  chargesheet_filed: 'Charge sheet filed',
}

export default function MaskScreen({ onUseFacts }) {
  const [text, setText] = useState(SAMPLE)
  const [hits, setHits] = useState(null)
  const [rejected, setRejected] = useState(new Set())
  const [manual, setManual] = useState([])
  const [word, setWord] = useState('')
  const [kind, setKind] = useState('PERSON')
  const [caseId, setCaseId] = useState('CR-123-2026')
  const [password, setPassword] = useState('')
  const [res, setRes] = useState(null)
  const [showReal, setShowReal] = useState(false)
  const [llm, setLlm] = useState('')
  const [unmasked, setUnmasked] = useState(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [upInfo, setUpInfo] = useState(null)
  const [cases, setCases] = useState([])
  const [facts, setFacts] = useState(null)
  const [saved, setSaved] = useState('')

  useEffect(() => {
    listCases().then(setCases)
  }, [])

  const run = (fn) => async () => {
    setBusy(true)
    setErr('')
    try {
      await fn()
    } catch (e) {
      setErr(e.message)
    } finally {
      setBusy(false)
    }
  }

  const detect = run(async () => {
    setHits((await detectPII(text)).hits)
    setRejected(new Set())
    setRes(null)
    setUnmasked(null)
  })

  const toggle = (id) =>
    setRejected((p) => {
      const n = new Set(p)
      if (n.has(id)) n.delete(id)
      else n.add(id)
      return n
    })

  const addWord = () => {
    const w = word.trim()
    if (w) setManual((m) => [...m, { kind, value: w, alias_of: null }])
    setWord('')
  }

  const onSelect = () => {
    const s = window.getSelection().toString().trim()
    if (s && s.length < 80) setWord(s)
  }

  const items = () => {
    const seen = new Set()
    return [
      ...hits.filter((h) => !rejected.has(h.id)).map((h) => ({ kind: h.kind, value: h.text, alias_of: h.alias_of })),
      ...manual,
    ].filter((i) => {
      const k = `${i.kind}|${i.value}`
      return seen.has(k) ? false : seen.add(k)
    })
  }

  const mask = run(async () => {
    setRes(await applyMask({ text, items: items(), case_id: caseId, password }))
    setShowReal(false)
  })

  const unmask = run(async () => {
    setUnmasked(await unmaskText({ text: llm, case_id: caseId, password }))
  })

  const upload = (file) =>
    run(async () => {
      const d = await uploadDoc(file)
      setText(d.text)
      setUpInfo({ name: file.name, engine: d.engine, method: d.method, pages: d.pages, warnings: d.warnings, chars: d.chars })
      setHits(null)
      setRes(null)
      setFacts(null)
    })()

  const getFacts = run(async () => {
    const f = (await extractFacts(res.masked)).facts
    setFacts(Object.fromEntries(Object.entries(f).map(([k, v]) => [k, { ...v, value: String(v.value) }])))
    setSaved('')
  })

  const firstToken = (kind) => res.tokens.find((t) => t.kind === kind)?.token || ''

  const flat = () => {
    const out = Object.fromEntries(Object.entries(facts).map(([k, v]) => [k, v.value]))
    out.petitioner_name = firstToken('ACCUSED')
    out.address = firstToken('ADDRESS')
    out._case_id = caseId
    return out
  }

  const save = run(async () => {
    await saveCase(caseId, { masked_text: res.masked, facts: flat() })
    setSaved('Saved. Only masked text and facts are stored in the case.')
    listCases().then(setCases)
  })

  const accepted = hits ? hits.length - rejected.size : 0

  return (
    <main className="mx-auto grid max-w-6xl gap-6 p-6 lg:grid-cols-2">
      <section className="space-y-4">
        <div className="rounded-xl border border-line bg-card p-5">
          <h2 className="font-serif text-lg text-navy">1. Case text</h2>
          <label className="mt-3 block text-sm text-muted">
            Upload FIR, remand report or charge sheet (PDF, scan, photo, DOCX, TXT). Read on this computer only.
            <input
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.tif,.tiff,.docx,.txt"
              className="mt-1 block text-ink"
              onChange={(e) => e.target.files[0] && upload(e.target.files[0])}
            />
          </label>
          {upInfo && (
            <p className="mt-2 text-xs text-muted">
              {upInfo.name}: {upInfo.pages} page(s), {upInfo.chars} characters, read by {upInfo.method}{upInfo.engine ? ` (${upInfo.engine})` : ''}.
              {upInfo.method !== 'text' && upInfo.method !== 'plain' && ' OCR can misread. Check the text below.'}
              {upInfo.warnings.map((w) => (
                <span key={w} className="block text-warn">
                  {w}
                </span>
              ))}
            </p>
          )}
          <textarea
            className={`${field} mt-3 h-40 font-serif`}
            value={text}
            onChange={(e) => {
              setText(e.target.value)
              setHits(null)
              setRes(null)
            }}
          />
          <button className={`${btn} mt-3`} onClick={detect} disabled={busy || !text.trim()}>
            Detect personal details
          </button>
        </div>

        {hits && (
          <div className="rounded-xl border border-line bg-card p-5">
            <h2 className="font-serif text-lg text-navy">2. Review</h2>
            <p className="mt-1 text-sm text-muted">
              {accepted} of {hits.length} will be masked. Click a highlight to reject or accept it. Select text to add a
              missed word.
            </p>
            <div onMouseUp={onSelect} className="mt-3 whitespace-pre-wrap rounded-lg bg-white p-3 font-serif leading-8">
              <Highlighted text={text} hits={hits} rejected={rejected} onToggle={toggle} />
            </div>
            <div className="mt-3 flex gap-2">
              <input className={field} placeholder="Missed word or phrase" value={word} onChange={(e) => setWord(e.target.value)} />
              <select className="rounded-lg border border-line bg-white px-2" value={kind} onChange={(e) => setKind(e.target.value)}>
                {MANUAL_KINDS.map((k) => (
                  <option key={k}>{k}</option>
                ))}
              </select>
              <button className={btn} onClick={addWord} disabled={!word.trim()}>
                Add
              </button>
            </div>
            {manual.length > 0 && (
              <div className="mt-2 flex flex-wrap gap-2">
                {manual.map((m, i) => (
                  <span key={i} className={`rounded-full px-2 py-0.5 text-xs ${styleFor(m.kind)}`}>
                    {m.value} ({m.kind})
                    <button className="ml-1" onClick={() => setManual((x) => x.filter((_, j) => j !== i))} aria-label="Remove">
                      ×
                    </button>
                  </span>
                ))}
              </div>
            )}
          </div>
        )}
      </section>

      <section className="space-y-4">
        {err && <p className="rounded-lg bg-bad/10 px-3 py-2 text-bad">{err}</p>}

        {hits && (
          <div className="rounded-xl border border-line bg-card p-5">
            <h2 className="font-serif text-lg text-navy">3. Mask and save vault</h2>
            <div className="mt-3 grid grid-cols-2 gap-3">
              <label className="block">
                <span className="text-sm text-muted">Case ID</span>
                <input className={field} list="case-ids" value={caseId} onChange={(e) => setCaseId(e.target.value)} />
                <datalist id="case-ids">
                  {cases.map((c) => (
                    <option key={c.id} value={c.id} />
                  ))}
                </datalist>
              </label>
              <label className="block">
                <span className="text-sm text-muted">Vault password</span>
                <input type="password" className={field} value={password} onChange={(e) => setPassword(e.target.value)} />
              </label>
            </div>
            <p className="mt-2 text-xs text-muted">
              Real values are stored only in an encrypted vault on this computer. Same case ID and password reuse the same tokens.
            </p>
            <button className={`${btn} mt-3`} onClick={mask} disabled={busy || !password || !caseId}>
              Mask text
            </button>
          </div>
        )}

        {res && (
          <div className="rounded-xl border border-line bg-card p-5">
            <div className="flex items-center justify-between">
              <h2 className="font-serif text-lg text-navy">Masked text</h2>
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={showReal} onChange={(e) => setShowReal(e.target.checked)} />
                Show real text
              </label>
            </div>
            <div className="mt-3 whitespace-pre-wrap rounded-lg bg-white p-3 font-serif leading-7">
              {showReal ? text : res.masked}
            </div>
            <div
              className={`mt-3 rounded-lg px-3 py-2 text-sm font-medium ${res.leak.ok ? 'bg-ok/10 text-ok' : 'bg-bad/10 text-bad'}`}
            >
              {res.leak.ok ? (
                'Leak check passed. Safe to send.'
              ) : (
                <>
                  Leak check failed. Do not send.
                  <ul className="mt-1 list-disc pl-5 font-normal">
                    {res.leak.leaked_values.map((v) => (
                      <li key={v}>Still present: {v}</li>
                    ))}
                    {res.leak.leftover_patterns.map((p, i) => (
                      <li key={i}>
                        Possible {p.kind}: {p.text}
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </div>
            <div className="mt-3 flex flex-wrap gap-2">
              {res.tokens.map((t) => (
                <span key={t.token} className={`rounded-full px-2 py-0.5 text-xs ${styleFor(t.kind)}`}>
                  {t.token} x{t.count}
                </span>
              ))}
            </div>
            <button
              className={`${btn} mt-3`}
              disabled={!res.leak.ok}
              onClick={() => navigator.clipboard.writeText(res.masked)}
            >
              Copy masked text
            </button>
          </div>
        )}

        {res && (
          <div className="rounded-xl border border-line bg-card p-5">
            <h2 className="font-serif text-lg text-navy">4. Case facts</h2>
            <p className="mt-1 text-sm text-muted">Read from the masked text. Check each value against the document.</p>
            <button className={`${btn} mt-3`} onClick={getFacts} disabled={busy || !res.leak.ok}>
              Extract facts
            </button>
            {facts && (
              <>
                {Object.keys(facts).length === 0 && <p className="mt-3 text-sm text-warn">No facts found. Fill them in the Petition tab.</p>}
                <div className="mt-3 space-y-2">
                  {Object.entries(facts).map(([k, v]) => (
                    <label key={k} className="block">
                      <span className="text-sm text-muted">{FACT_LABEL[k] || k}</span>
                      <input
                        className={field}
                        value={v.value}
                        onChange={(e) => setFacts((p) => ({ ...p, [k]: { ...p[k], value: e.target.value } }))}
                      />
                      <span className="block text-xs text-muted">From: "{v.evidence}"</span>
                      {v.note && <span className="block text-xs text-warn">{v.note}</span>}
                    </label>
                  ))}
                </div>
                <div className="mt-3 flex flex-wrap gap-2">
                  <button className={btn} onClick={save} disabled={busy || !caseId}>
                    Save to case
                  </button>
                  <button className={btn} onClick={() => onUseFacts(flat())}>
                    Use in Petition
                  </button>
                </div>
                {saved && <p className="mt-2 text-sm text-ok">{saved}</p>}
              </>
            )}
          </div>
        )}

        {res && (
          <div className="rounded-xl border border-line bg-card p-5">
            <h2 className="font-serif text-lg text-navy">5. Unmask the LLM reply</h2>
            <textarea
              className={`${field} mt-3 h-28 font-serif`}
              placeholder="Paste text containing tokens like [ACCUSED_1]"
              value={llm}
              onChange={(e) => setLlm(e.target.value)}
            />
            <button className={`${btn} mt-3`} onClick={unmask} disabled={busy || !llm.trim()}>
              Unmask
            </button>
            {unmasked && (
              <>
                <div className="mt-3 whitespace-pre-wrap rounded-lg bg-white p-3 font-serif leading-7">{unmasked.text}</div>
                {unmasked.unknown_tokens.length > 0 && (
                  <p className="mt-2 rounded-lg bg-warn/10 px-3 py-2 text-sm text-warn">
                    Unknown tokens (the model may have invented them): {unmasked.unknown_tokens.join(', ')}
                  </p>
                )}
              </>
            )}
          </div>
        )}
      </section>
    </main>
  )
}
