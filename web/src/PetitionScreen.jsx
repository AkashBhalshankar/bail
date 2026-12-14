import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { checkDraft, downloadDocx, generateDraft, getSubstances } from './api'

const field = 'w-full rounded-lg border border-line bg-white px-3 py-2'
const btn = 'rounded-lg bg-navy px-4 py-2 text-sm font-medium text-white disabled:opacity-50'

const INITIAL = {
  petitioner_name: '',
  relation: '',
  age: '',
  occupation: '',
  address: '',
  police_station: '',
  crime_no: '',
  crime_year: String(new Date().getFullYear()),
  sections: '',
  arrested: true,
  arrest_date: '',
  chargesheet_filed: false,
  ndps: true,
  substance: 'ganja',
  grams: '',
  s67_statement_only: false,
  trial_delay: false,
  s37_basis: '',
  antecedents: '',
  extra_facts: '',
}

const SAMPLE = {
  ...INITIAL,
  petitioner_name: 'Raju Kumar',
  relation: 'S/o Venkat Rao',
  age: '30',
  occupation: 'driver',
  address: 'H.No 4-5-6, Miyapur Colony, Hyderabad',
  police_station: 'Miyapur',
  crime_no: '123',
  sections: '8(c) r/w 20(b)(ii)(C) of the NDPS Act',
  arrest_date: '2026-09-01',
  chargesheet_filed: true,
  grams: '25000',
}

function Input({ label, ...p }) {
  return (
    <label className="block">
      <span className="text-sm text-muted">{label}</span>
      <input className={field} {...p} />
    </label>
  )
}
function Check({ label, ...p }) {
  return (
    <label className="flex items-center gap-2 text-sm">
      <input type="checkbox" {...p} />
      {label}
    </label>
  )
}

// [[PLACEHOLDER]] text is highlighted so the advocate fills it in
function Text({ text }) {
  return text.split(/(\[\[[^\]]+\]\])/).map((p, i) =>
    p.startsWith('[[') ? (
      <mark key={i} className="rounded bg-gold/30 px-0.5">
        {p.slice(2, -2)}
      </mark>
    ) : (
      <span key={i}>{p}</span>
    ),
  )
}

const ALIGN = { center_bold: 'text-center font-bold', title: 'text-center font-bold', center: 'text-center', right: 'text-right', left: '', heading: 'font-bold' }
const LABELLED = new Set(['numbered', 'lettered', 'bullet'])

function AutoTA({ value, onChange, className }) {
  const ref = useRef(null)
  useLayoutEffect(() => {
    const el = ref.current
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight}px`
  }, [value])
  return <textarea ref={ref} rows={1} value={value} onChange={(e) => onChange(e.target.value)} className={className} />
}

// numbered paragraphs get 1. 2. 3. and lettered grounds get (A) (B) (C) again after any add or delete
function renumber(blocks) {
  let n = 0
  let l = 0
  return blocks.map((b) => {
    if (b.kind === 'numbered') return { ...b, label: `${++n}.` }
    if (b.kind === 'lettered') return { ...b, label: `(${String.fromCharCode(64 + ++l)})` }
    return b
  })
}

function Paper({ blocks, editing, onChange, onRemove, onAdd }) {
  return (
    <div className="rounded-lg border border-line bg-white p-8 font-serif text-[15px] leading-7 text-ink shadow-sm">
      {blocks.map((b, i) =>
        editing ? (
          <div key={i} className="group mb-2 flex items-start gap-2">
            <span className="mt-1 w-9 shrink-0 text-right text-muted">{b.label}</span>
            <AutoTA
              value={b.text}
              onChange={(t) => onChange(i, t)}
              className={`w-full resize-none rounded border border-transparent bg-cream/40 px-2 py-1 hover:border-line focus:border-gold focus:outline-none ${ALIGN[b.kind] || 'text-justify'}`}
            />
            <span className="flex shrink-0 flex-col text-xs">
              <button onClick={() => onAdd(i)} className="text-navy underline" title="Add a paragraph below">
                + add
              </button>
              <button onClick={() => onRemove(i)} className="text-bad underline" title="Delete this paragraph">
                delete
              </button>
            </span>
          </div>
        ) : (
          <p key={i} className={`mb-3 ${ALIGN[b.kind] || 'text-justify'}`}>
            {b.label && <span className="mr-2 inline-block w-8">{b.label}</span>}
            <Text text={b.text} />
          </p>
        ),
      )}
    </div>
  )
}

const TEXT_FACTS = ['petitioner_name', 'relation', 'occupation', 'address', 'police_station', 'crime_no', 'crime_year', 'sections', 'arrest_date', 'substance', 'grams', 'age']

function formFromFacts(cf) {
  const out = {}
  TEXT_FACTS.forEach((k) => {
    if (cf[k] !== undefined && cf[k] !== '') out[k] = cf[k]
  })
  if (cf.chargesheet_filed) out.chargesheet_filed = cf.chargesheet_filed === 'true'
  if (cf.substance || cf.grams) out.ndps = true
  return out
}

export default function PetitionScreen({ selected, caseFacts }) {
  const [subs, setSubs] = useState({})
  const [f, setF] = useState(() => ({ ...INITIAL, ...(caseFacts ? formFromFacts(caseFacts) : {}) }))
  const [draft, setDraft] = useState(() => {
    try {
      return JSON.parse(sessionStorage.getItem('draft') || 'null')
    } catch {
      return null
    }
  })
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [editing, setEditing] = useState(false)
  const [dirty, setDirty] = useState(() => sessionStorage.getItem('draftDirty') === '1')
  const set = (k) => (e) => setF((p) => ({ ...p, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value }))

  useEffect(() => {
    getSubstances().catch(() => ({})).then(setSubs)
  }, [])

  const generate = async () => {
    if (dirty && !window.confirm('Regenerating will replace your edits. Continue?')) return
    setBusy(true)
    setErr('')
    try {
      const facts = {
        ...f,
        age: f.age ? Number(f.age) : null,
        arrest_date: f.arrest_date || null,
        substance: f.ndps ? f.substance : null,
        grams: f.ndps && f.grams !== '' ? Number(f.grams) : null,
      }
      delete facts.ndps
      setDraft(await generateDraft({ facts, authority_ids: selected.map((s) => s.id) }))
      setDirty(false)
      setEditing(false)
    } catch (e) {
      setErr(e.message)
    } finally {
      setBusy(false)
    }
  }

  const edit = (fn) => {
    setDraft((d) => fn(d))
    setDirty(true)
  }
  const section = (key) => ({
    onChange: (i, text) => edit((d) => ({ ...d, [key]: d[key].map((b, j) => (j === i ? { ...b, text } : b)) })),
    onRemove: (i) => edit((d) => ({ ...d, [key]: renumber(d[key].filter((_, j) => j !== i)) })),
    onAdd: (i) =>
      edit((d) => {
        const at = d[key][i]
        const kind = LABELLED.has(at.kind) ? at.kind : 'para'
        const next = [...d[key]]
        next.splice(i + 1, 0, { kind, label: '', text: '' })
        return { ...d, [key]: renumber(next) }
      }),
  })
  const setObjection = (i, k, v) =>
    edit((d) => ({ ...d, objections: d.objections.map((o, j) => (j === i ? { ...o, [k]: v } : o)) }))

  // survives a page reload, cleared when the tab closes
  useEffect(() => {
    if (draft) sessionStorage.setItem('draft', JSON.stringify(draft))
    sessionStorage.setItem('draftDirty', dirty ? '1' : '0')
  }, [draft, dirty])

  // keep the citation guard and the to-complete list live while editing
  useEffect(() => {
    if (!draft || !dirty) return
    const text = [...draft.petition.map((b) => b.text), ...draft.objections.map((o) => `${o.objection} ${o.reply}`)].join('\n')
    const t = setTimeout(async () => {
      try {
        const ids = [...new Set(draft.authorities.map((a) => a.id))]
        const nRefs = Math.max(0, ...draft.authorities.map((a) => Number(a.n) || 0))
        const g = await checkDraft({
          text,
          authority_ids: ids,
          n_refs: nRefs,
          n_prosecution_refs: draft.prosecution_authorities.length,
        })
        const all = [text, ...draft.note.map((b) => b.text)].join('\n')
        const placeholders = [...new Set([...all.matchAll(/\[\[([^\]]+)\]\]/g)].map((m) => m[1]))].sort()
        setDraft((d) => ({ ...d, guard: g, placeholders }))
      } catch {
        /* guard unreachable: keep the last result */
      }
    }, 600)
    return () => clearTimeout(t)
  }, [draft?.petition, draft?.objections, draft?.note, dirty]) // eslint-disable-line react-hooks/exhaustive-deps

  const [vaultCase, setVaultCase] = useState(caseFacts?._case_id || '')
  const [vaultPw, setVaultPw] = useState('')
  const [note, setNote] = useState('')

  const dl = async (part) => {
    setErr('')
    setNote('')
    try {
      const unknown = await downloadDocx(part, draft, vaultCase && vaultPw ? { case_id: vaultCase, password: vaultPw } : null)
      if (unknown.length) setNote(`These tokens are not in the vault and were left as they are: ${unknown.join(', ')}`)
    } catch (e) {
      setErr(e.message)
    }
  }

  return (
    <main className="mx-auto grid max-w-7xl gap-6 p-6 pb-28 lg:grid-cols-[360px_1fr]">
      <section className="space-y-3 self-start rounded-xl border border-line bg-card p-5">
        <div className="flex items-center justify-between">
          <h2 className="font-serif text-lg text-navy">Case facts</h2>
          <button className="text-sm text-navy underline" onClick={() => setF(SAMPLE)}>
            Fill sample
          </button>
        </div>
        <Input label="Petitioner (accused)" value={f.petitioner_name} onChange={set('petitioner_name')} />
        <Input label="Relation, e.g. S/o Venkat Rao" value={f.relation} onChange={set('relation')} />
        <div className="grid grid-cols-2 gap-3">
          <Input label="Age" type="number" value={f.age} onChange={set('age')} />
          <Input label="Occupation" value={f.occupation} onChange={set('occupation')} />
        </div>
        <Input label="Address" value={f.address} onChange={set('address')} />
        <div className="grid grid-cols-2 gap-3">
          <Input label="Police station" value={f.police_station} onChange={set('police_station')} />
          <Input label="Crime no." value={f.crime_no} onChange={set('crime_no')} />
        </div>
        <Input label="Offences / sections" value={f.sections} onChange={set('sections')} />
        <Check label="Arrested" checked={f.arrested} onChange={set('arrested')} />
        {f.arrested && <Input label="Arrest date" type="date" value={f.arrest_date} onChange={set('arrest_date')} />}
        <Check label="Charge sheet filed" checked={f.chargesheet_filed} onChange={set('chargesheet_filed')} />
        <Check label="NDPS case" checked={f.ndps} onChange={set('ndps')} />
        {f.ndps && (
          <div className="grid grid-cols-2 gap-3">
            <label className="block">
              <span className="text-sm text-muted">Substance</span>
              <select className={field} value={f.substance} onChange={set('substance')}>
                {Object.keys(subs).map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
            </label>
            <Input label="Grams seized" type="number" min="0" value={f.grams} onChange={set('grams')} />
          </div>
        )}
        <Check label="Prosecution relies on a s.67 statement" checked={f.s67_statement_only} onChange={set('s67_statement_only')} />
        <Check label="Trial delayed / unlikely to end soon" checked={f.trial_delay} onChange={set('trial_delay')} />
        <Input label="Basis for s.37 reasonable grounds (if commercial)" value={f.s37_basis} onChange={set('s37_basis')} />
        <Input label="Criminal antecedents (leave blank if none)" value={f.antecedents} onChange={set('antecedents')} />
        <Input label="Other facts to add" value={f.extra_facts} onChange={set('extra_facts')} />
        <p className="text-xs text-muted">
          Using {selected.length} authorit{selected.length === 1 ? 'y' : 'ies'} selected in Research.
        </p>
        <button className={`${btn} w-full`} onClick={generate} disabled={busy}>
          Generate draft
        </button>
        <p className="text-xs text-muted">Template only. Nothing leaves this computer.</p>
      </section>

      <section className="space-y-4">
        {err && <p className="rounded-lg bg-bad/10 px-3 py-2 text-bad">{err}</p>}
        {!draft && (
          <div className="rounded-xl border border-line bg-card p-5 text-sm text-muted">
            Fill the case facts, pick authorities in Research, then generate the draft. You get the petition, the list of
            authorities, likely objections with replies, and a one-page argument note.
          </div>
        )}
        {draft && (
          <>
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-full bg-navy/10 px-3 py-1 text-sm text-navy">
                {draft.route.label}: BNSS {draft.route.bnss} (CrPC {draft.route.crpc})
              </span>
              <span
                className={`rounded-full px-3 py-1 text-sm font-medium ${
                  draft.guard.ok ? 'bg-ok/15 text-ok' : 'bg-bad/15 text-bad'
                }`}
              >
                {draft.guard.ok ? 'Citation guard: passed' : `Citation guard: ${draft.guard.issues.length} problem(s)`}
              </span>
              <button
                className={`ml-auto rounded-lg border px-4 py-2 text-sm font-medium ${editing ? 'border-gold bg-gold text-white' : 'border-gold text-gold'}`}
                onClick={() => setEditing(!editing)}
              >
                {editing ? 'Done editing' : 'Edit draft'}
              </button>
              <button className={btn} onClick={() => dl('petition')}>
                Petition (DOCX)
              </button>
              <button className={btn} onClick={() => dl('note')}>
                Note and objections (DOCX)
              </button>
            </div>

            <div className="flex flex-wrap items-end gap-3 rounded-lg border border-line bg-white p-3">
              <label className="block">
                <span className="text-sm text-muted">Case ID (to put real names back)</span>
                <input className={field} value={vaultCase} onChange={(e) => setVaultCase(e.target.value)} />
              </label>
              <label className="block">
                <span className="text-sm text-muted">Vault password</span>
                <input type="password" className={field} value={vaultPw} onChange={(e) => setVaultPw(e.target.value)} />
              </label>
              <p className="basis-full text-xs text-muted">
                {vaultCase && vaultPw
                  ? 'The DOCX will contain real names. Names are restored only in the file, never on this screen.'
                  : 'Leave blank to download with tokens like [ACCUSED_1].'}
              </p>
            </div>
            {note && <p className="rounded-lg bg-warn/10 px-3 py-2 text-sm text-warn">{note}</p>}

            {draft.guard.issues.map((i, k) => (
              <p key={k} className="rounded-lg bg-bad/10 px-3 py-2 text-sm text-bad">
                {i.kind.replace('_', ' ')}: {i.text}. {i.detail}
              </p>
            ))}
            {draft.warnings.map((w) => (
              <p key={w} className="rounded-lg bg-warn/10 px-3 py-2 text-sm text-warn">
                {w}
              </p>
            ))}
            {draft.placeholders.length > 0 && (
              <p className="rounded-lg bg-gold/15 px-3 py-2 text-sm">
                To complete before filing: {draft.placeholders.join('; ')}
              </p>
            )}

            {editing && (
              <p className="rounded-lg bg-navy/10 px-3 py-2 text-sm text-navy">
                Editing. The citation guard re-checks as you type. Edits live in this tab only: download the DOCX to keep them.
              </p>
            )}
            <Paper blocks={draft.petition} editing={editing} {...section('petition')} />

            {draft.authorities.length > 0 && (
              <div className="overflow-x-auto rounded-xl border border-line bg-card p-5">
                <h3 className="mb-2 font-serif text-lg text-navy">Authorities</h3>
                <table className="w-full text-left text-sm">
                  <thead className="text-muted">
                    <tr>
                      <th className="pr-3">Ref</th>
                      <th className="pr-3">Case</th>
                      <th className="pr-3">Citation</th>
                      <th className="pr-3">Para</th>
                      <th>Proposition</th>
                    </tr>
                  </thead>
                  <tbody>
                    {draft.authorities.map((a, i) => (
                      <tr key={i} className="border-t border-line align-top">
                        <td className="py-1 pr-3 font-semibold">[{a.n}]</td>
                        <td className="pr-3">{a.name}</td>
                        <td className="pr-3">{a.citation}</td>
                        <td className="pr-3">{a.para ?? ''}</td>
                        <td>{a.proposition}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <div className="space-y-3">
              <h3 className="font-serif text-lg text-navy">Likely objections and replies</h3>
              {draft.objections.map((o, i) => (
                <div key={i} className="grid gap-2 md:grid-cols-2">
                  <div className="rounded-lg border border-bad/30 bg-bad/5 p-3 text-sm">
                    <b className="text-bad">Objection. </b>
                    {editing ? (
                      <AutoTA value={o.objection} onChange={(v) => setObjection(i, 'objection', v)} className="mt-1 w-full resize-none rounded border border-line bg-white px-2 py-1" />
                    ) : (
                      o.objection
                    )}
                  </div>
                  <div className="rounded-lg border border-ok/30 bg-ok/5 p-3 text-sm">
                    <b className="text-ok">Reply. </b>
                    {editing ? (
                      <AutoTA value={o.reply} onChange={(v) => setObjection(i, 'reply', v)} className="mt-1 w-full resize-none rounded border border-line bg-white px-2 py-1" />
                    ) : (
                      <Text text={o.reply} />
                    )}
                  </div>
                </div>
              ))}
            </div>

            <div>
              <h3 className="mb-2 font-serif text-lg text-navy">Argument note</h3>
              <Paper blocks={draft.note} editing={editing} {...section('note')} />
            </div>
          </>
        )}
      </section>
    </main>
  )
}
