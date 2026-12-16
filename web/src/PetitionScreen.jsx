import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { checkDraft, downloadDocx, generateDraft, getCase, getSubstances, saveCase, unmaskText } from './api'

const field = 'w-full rounded-lg border border-line bg-white px-3 py-2'
const btn = 'rounded-lg bg-navy px-4 py-2 text-sm font-medium text-white disabled:opacity-50'

const INITIAL = {
  petitioner_name: '',
  accused_no: '1',
  relation: '',
  age: '',
  occupation: '',
  address: '',
  police_station: '',
  crime_no: '',
  crime_year: '',
  sections: '',
  arrested: null,
  arrest_date: '',
  chargesheet_filed: null,
  bailable: null,
  before_magistrate: null,
  death_life_or_min_10yrs: null,
  extension_granted: null,
  extended_deadline: '',
  ndps: false,
  denies_allegations: false,
  no_antecedents: false,
  fixed_residence: false,
  cooperating: false,
  substance: '',
  grams: '',
  earlier_bail: '',
  s67_statement_only: false,
  trial_delay: false,
  s37_basis: '',
  antecedents: '',
  extra_facts: '',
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

function TriSelect({ label, value, onChange }) {
  return (
    <label className="block">
      <span className="text-sm text-muted">{label}</span>
      <select className={field} value={value == null ? '' : String(value)} onChange={(e) => onChange(e.target.value === '' ? null : e.target.value === 'true')}>
        <option value="">Confirm from the record</option>
        <option value="true">Yes</option>
        <option value="false">No</option>
      </select>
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
const escapeHtml = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c])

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

const TEXT_FACTS = ['petitioner_name', 'accused_no', 'relation', 'occupation', 'address', 'police_station', 'crime_no', 'crime_year', 'sections', 'arrest_date', 'extended_deadline', 'substance', 'grams', 'age']
const BOOLEAN_FACTS = ['arrested', 'chargesheet_filed', 'bailable', 'before_magistrate', 'death_life_or_min_10yrs', 'extension_granted']

function formFromFacts(cf) {
  const out = {}
  TEXT_FACTS.forEach((k) => {
    if (cf[k] !== undefined && cf[k] !== '') out[k] = cf[k]
  })
  BOOLEAN_FACTS.forEach((k) => {
    if (cf[k] != null && cf[k] !== '') out[k] = cf[k] === true || cf[k] === 'true'
  })
  if (cf.substance || cf.grams || cf.ndps_sections || /ndps/i.test(cf.sections || '')) out.ndps = true
  return out
}

export default function PetitionScreen({ selected, caseFacts, vaultPassword = '' }) {
  const draftKey = `draft:${caseFacts?._case_id || 'local'}`
  const draftDirtyKey = `draftDirty:${caseFacts?._case_id || 'local'}`
  const [subs, setSubs] = useState({})
  const [f, setF] = useState(() => ({ ...INITIAL, ...(caseFacts ? formFromFacts(caseFacts) : {}) }))
  const [draft, setDraft] = useState(() => {
    try {
      return JSON.parse(sessionStorage.getItem(draftKey) || 'null')
    } catch {
      return null
    }
  })
  const [showFacts, setShowFacts] = useState(() => !draft)
  const [editImportedFacts, setEditImportedFacts] = useState(false)
  const outputRef = useRef(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [editing, setEditing] = useState(false)
  const [factStep, setFactStep] = useState(0)
  const factSteps = ['People & case', 'Incident & charges', 'Custody & court', 'Review']
  const hasImportedFacts = Boolean(caseFacts && Object.keys(formFromFacts(caseFacts)).length)
  const [formLoaded, setFormLoaded] = useState(!caseFacts?._case_id || !vaultPassword)
  const [formDirty, setFormDirty] = useState(false)
  const [formSaveStatus, setFormSaveStatus] = useState('')
  const [dirty, setDirty] = useState(() => sessionStorage.getItem(draftDirtyKey) === '1')
  const vaultCase = caseFacts?._case_id || ''
  const vaultPw = vaultPassword
  const updateFacts = (updater) => { setFormDirty(true); setErr(''); setF(updater) }
  const set = (k) => (e) => updateFacts((p) => ({ ...p, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value }))
  const ndpsThresholds = f.ndps ? subs[f.substance] : null
  const commercialNdps = Boolean(ndpsThresholds && f.grams !== '' && Number(f.grams) >= ndpsThresholds.commercial)
  const overCommercialBaseline = Boolean(f.arrest_date && Math.floor((Date.now() - Date.parse(`${f.arrest_date}T00:00:00Z`)) / 86400000) > 180)
  const requiredMissing = []
  if (!String(f.sections || '').trim()) requiredMissing.push({ label: 'charged sections', step: 1 })
  if (f.arrested == null) requiredMissing.push({ label: 'arrest status', step: 2 })
  if (f.arrested === true) {
    if (f.chargesheet_filed == null) requiredMissing.push({ label: 'charge-sheet status', step: 2 })
    if (!f.arrest_date) requiredMissing.push({ label: 'arrest date', step: 2 })
    if (!f.ndps && f.bailable == null) requiredMissing.push({ label: 'offence bailability', step: 2 })
    if (!f.ndps && f.bailable === false && f.before_magistrate == null) requiredMissing.push({ label: 'court/forum', step: 2 })
    if (!f.ndps && f.bailable === false && f.chargesheet_filed === false && f.death_life_or_min_10yrs == null) requiredMissing.push({ label: 'maximum sentence', step: 2 })
  }
  if (f.ndps && (!f.substance || f.grams === '')) requiredMissing.push({ label: 'NDPS substance and quantity', step: 1 })

  useEffect(() => {
    getSubstances().catch(() => ({})).then(setSubs)
  }, [])

  useEffect(() => {
    let live = true
    if (!vaultCase || !vaultPw) { setFormLoaded(true); return () => { live = false } }
    getCase(vaultCase, vaultPw).then((saved) => {
      if (!live) return
      if (saved?.petition_form) setF((current) => {
        const restored = { ...saved.petition_form }
        // Empty values in an older saved form must not erase facts extracted from this upload.
        Object.keys(restored).forEach((key) => { if (restored[key] === '' || restored[key] == null) delete restored[key] })
        return { ...current, ...restored }
      })
      setFormLoaded(true)
    }).catch((e) => { if (live) { setFormSaveStatus(e.message); setFormLoaded(true) } })
    return () => { live = false }
  }, [vaultCase, vaultPw])

  useEffect(() => {
    if (!formLoaded || !formDirty) return
    if (!vaultCase || !vaultPw) { setFormSaveStatus('Enter the case vault password on Case papers to enable encrypted autosave.'); return }
    const timer = setTimeout(() => {
      saveCase(vaultCase, { password: vaultPw, petition_form: f }).then(() => {
        setFormDirty(false)
        setFormSaveStatus('Progress saved encrypted in this case vault.')
      }).catch((e) => setFormSaveStatus(e.message))
    }, 650)
    return () => clearTimeout(timer)
  }, [f, formLoaded, formDirty, vaultCase, vaultPw])

  useEffect(() => {
    if (draft && !showFacts) requestAnimationFrame(() => outputRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }))
  }, [draft, showFacts])

  const generate = async () => {
    if (requiredMissing.length) {
      setFactStep(requiredMissing[0].step)
      setErr(`Please confirm ${requiredMissing.map((x) => x.label).join(', ')} before generating the petition.`)
      return
    }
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
        ndps_sections: f.ndps ? (String(f.sections || '').match(/\b\d{1,2}[A-Z]?\b/gi) || []).map((x) => x.toUpperCase()) : [],
        extension_granted: f.extension_granted,
        extended_deadline: f.extended_deadline || null,
      }
      delete facts.ndps
      setDraft(await generateDraft({ facts, authority_ids: selected.map((s) => s.id) }))
      setDirty(false)
      setEditing(false)
      setShowFacts(false)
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
    if (draft) sessionStorage.setItem(draftKey, JSON.stringify(draft))
    sessionStorage.setItem(draftDirtyKey, dirty ? '1' : '0')
  }, [draft, dirty, draftKey, draftDirtyKey])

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

  const printPdf = async () => {
    const win = window.open('', '_blank')
    if (!win) { setErr('Allow the print window to open, then try again.'); return }
    setErr('')
    try {
      let printable = draft
      const raw = JSON.stringify(draft)
      if (vaultCase && vaultPw) printable = JSON.parse((await unmaskText({ text: raw, case_id: vaultCase, password: vaultPw })).text)
      else if (/\[[A-Z]+_\d+\]/.test(raw)) throw new Error('Enter the case vault password on Case papers to restore names for the PDF.')
      const paras = (printable.petition || []).map((b) => `<p class="${['center_bold','title','center'].includes(b.kind) ? 'center' : ''}">${b.label ? `<b>${escapeHtml(b.label)}</b> ` : ''}${escapeHtml(b.text)}</p>`).join('')
      const authorities = (printable.authorities || []).map((a) => `<li>[${escapeHtml(a.n)}] ${escapeHtml(a.name)}. ${escapeHtml(a.citation)}${a.para ? `, para ${escapeHtml(a.para)}` : ''}. ${escapeHtml(a.proposition)}</li>`).join('')
      win.document.write(`<!doctype html><html><head><meta charset="utf-8"><title>Bail petition</title><style>@page{size:A4;margin:22mm}body{font:12pt Georgia,serif;color:#111;line-height:1.65}p{text-align:justify;margin:0 0 12px}.center{text-align:center}h2{font-size:13pt;margin-top:22px}li{margin:0 0 8px}</style></head><body>${paras}${authorities ? `<h2>Authorities</h2><ol>${authorities}</ol>` : ''}</body></html>`)
      win.document.close()
      win.focus()
      win.print()
    } catch (e) { win.close(); setErr(e.message) }
  }

  return (
    <main className="mx-auto max-w-4xl space-y-6 p-6 pb-28">
      {(!draft || showFacts) && <section className="petition-entry mx-auto w-full max-w-3xl space-y-5 rounded-2xl border border-line bg-card p-6 shadow-sm sm:p-8">
        <div className="flex items-center justify-between">
          <h2 className="font-serif text-lg text-navy">Petition details</h2>
          {hasImportedFacts && <button type="button" className="text-xs font-semibold text-navy underline" onClick={() => setEditImportedFacts((v) => !v)}>{editImportedFacts ? 'Done editing' : 'Edit case facts'}</button>}
        </div>
        {hasImportedFacts && <p className="text-sm text-muted">Your reviewed case facts are carried forward. Add only the missing petition details.</p>}
        {err && <p role="alert" className="rounded-xl bg-bad/10 px-4 py-3 text-sm text-bad">{err}</p>}
        <div className="petition-fact-steps" aria-label="Petition facts progress">
          {factSteps.map((title, i) => <button type="button" key={title} onClick={() => setFactStep(i)} className={`petition-fact-step ${factStep === i ? 'active' : ''} ${i < factStep ? 'complete' : ''}`}><span>{`0${i + 1}`}</span>{title}</button>)}
        </div>
        <p className="text-sm text-muted">{factStep < 3 ? 'Add what the records show; skip anything that does not apply.' : 'Review the key details before generating your draft.'}</p>

        {factStep === 0 && hasImportedFacts && !editImportedFacts && <details className="rounded-xl border border-line bg-white p-4 text-sm">
          <summary className="cursor-pointer font-semibold text-navy">View details already taken from the case file</summary>
          <div className="mt-3 grid gap-2 text-muted sm:grid-cols-2">{[['Petitioner', f.petitioner_name], ['Address', f.address], ['Police station', f.police_station], ['Crime no.', f.crime_no], ['Year', f.crime_year], ['Sections', f.sections]].filter(([, value]) => value).map(([label, value]) => <p key={label}><b className="text-ink">{label}:</b> {value}</p>)}</div>
        </details>}
        {factStep === 0 && <div className="space-y-3">
          {(!hasImportedFacts || editImportedFacts || !f.petitioner_name) && <Input label="Petitioner (accused)" value={f.petitioner_name} onChange={set('petitioner_name')} />}
          {(!hasImportedFacts || editImportedFacts || !f.accused_no) && <Input label="Accused number" value={f.accused_no} onChange={set('accused_no')} />}
          {(!hasImportedFacts || editImportedFacts || !f.address) && <Input label="Address" value={f.address} onChange={set('address')} />}
          {(!hasImportedFacts || editImportedFacts || !f.police_station) && <Input label="Police station" value={f.police_station} onChange={set('police_station')} />}
          {(!hasImportedFacts || editImportedFacts || !f.crime_no) && <Input label="Crime no." value={f.crime_no} onChange={set('crime_no')} />}
          {(!hasImportedFacts || editImportedFacts || !f.crime_year) && <Input label="Year" value={f.crime_year} onChange={set('crime_year')} />}
          <details className="rounded-xl border border-line bg-white p-3"><summary className="cursor-pointer text-sm font-semibold text-navy">Add optional identity details</summary><div className="mt-3 space-y-3"><Input label="Relation (for example, S/o ...)" value={f.relation} onChange={set('relation')} /><div className="grid grid-cols-2 gap-3"><Input label="Age" type="number" value={f.age} onChange={set('age')} /><Input label="Occupation" value={f.occupation} onChange={set('occupation')} /></div></div></details>
          {hasImportedFacts && !editImportedFacts && [f.petitioner_name, f.accused_no, f.relation, f.age, f.occupation, f.address, f.police_station, f.crime_no, f.crime_year].every(Boolean) && <p className="rounded-lg bg-ok/10 p-3 text-sm text-ok">All case identity details are filled from the reviewed file.</p>}
        </div>}

        {factStep === 1 && <div className="space-y-3">
          {hasImportedFacts && !editImportedFacts && <details className="rounded-xl border border-line bg-white p-3 text-sm"><summary className="cursor-pointer font-semibold text-navy">View offence details from the case file</summary><div className="mt-2 space-y-1 text-muted"><p>{f.sections || 'Sections not recorded'}</p>{f.ndps && <p>{f.substance || 'Substance not recorded'} - {f.grams || 'Quantity not recorded'} g</p>}</div></details>}
          {(!hasImportedFacts || editImportedFacts || !f.sections) && <Input label="Offences / sections as written in the record" value={f.sections} onChange={set('sections')} />}
          {(!hasImportedFacts || editImportedFacts || !f.ndps) && <Check label="This is an NDPS case" checked={f.ndps} onChange={set('ndps')} />}
          {f.ndps && <div className="space-y-3 rounded-xl bg-warn/10 p-3"><p className="text-xs text-warn">Confirm the substance and seized quantity from the record.</p><div className="grid grid-cols-2 gap-3">{(!hasImportedFacts || editImportedFacts || !f.substance) && <label className="block"><span className="text-sm text-muted">Substance</span><select className={field} value={f.substance} onChange={set('substance')}><option value="">Select substance</option>{Object.keys(subs).map((substance) => <option key={substance}>{substance}</option>)}</select></label>}{(!hasImportedFacts || editImportedFacts || !f.grams) && <Input label="Quantity (grams)" type="number" min="0" value={f.grams} onChange={set('grams')} />}</div></div>}
          <details className="rounded-xl border border-line bg-white p-3"><summary className="cursor-pointer text-sm font-semibold text-navy">Add optional incident details</summary><div className="mt-3 space-y-3"><Check label="Prosecution relies on a section 67 statement" checked={f.s67_statement_only} onChange={set('s67_statement_only')} /><Input label="Other important incident facts" value={f.extra_facts} onChange={set('extra_facts')} /></div></details>
        </div>}

        {factStep === 2 && <div className="space-y-3">
          {hasImportedFacts && !editImportedFacts && <div className="rounded-xl bg-cream p-4 text-sm"><p><b>Custody:</b> {f.arrested === true ? `Arrested${f.arrest_date ? ` on ${f.arrest_date}` : ''}` : f.arrested === false ? 'Not arrested' : 'Not recorded'}</p><p className="mt-1"><b>Charge sheet:</b> {f.chargesheet_filed === true ? 'Filed' : f.chargesheet_filed === false ? 'Not filed' : 'Not recorded'}</p><p className="mt-1"><b>Court:</b> {f.before_magistrate === true ? 'Magistrate' : f.before_magistrate === false ? 'Sessions / other' : 'Not recorded'}</p><p className="mt-2 text-xs text-muted">Already taken from your reviewed file.</p></div>}
          {(!hasImportedFacts || editImportedFacts || f.arrested == null) && <TriSelect label="Has the accused been arrested?" value={f.arrested} onChange={(v) => updateFacts((p) => ({ ...p, arrested: v }))} />}
          {f.arrested && (!hasImportedFacts || editImportedFacts || !f.arrest_date) && <Input label="Arrest date" type="date" value={f.arrest_date} onChange={set('arrest_date')} />}
          {f.arrested && (!hasImportedFacts || editImportedFacts || f.chargesheet_filed == null) && <TriSelect label="Has the charge sheet been filed?" value={f.chargesheet_filed} onChange={(v) => updateFacts((p) => ({ ...p, chargesheet_filed: v }))} />}
          {f.arrested && !f.ndps && (!hasImportedFacts || editImportedFacts || f.bailable == null) && <TriSelect label="Is the charged offence bailable?" value={f.bailable} onChange={(v) => updateFacts((p) => ({ ...p, bailable: v }))} />}
          {f.arrested && !f.ndps && f.bailable === false && (!hasImportedFacts || editImportedFacts || f.before_magistrate == null) && <TriSelect label="Will the application be before a Magistrate?" value={f.before_magistrate} onChange={(v) => updateFacts((p) => ({ ...p, before_magistrate: v }))} />}
          {f.arrested && !f.ndps && f.chargesheet_filed === false && (!hasImportedFacts || editImportedFacts || f.death_life_or_min_10yrs == null) && <TriSelect label="Does any charged section carry death, life, or a minimum 10-year term?" value={f.death_life_or_min_10yrs} onChange={(v) => updateFacts((p) => ({ ...p, death_life_or_min_10yrs: v }))} />}
          {f.ndps && f.arrested && f.chargesheet_filed === false && commercialNdps && overCommercialBaseline && (!hasImportedFacts || editImportedFacts || f.extension_granted == null) && <TriSelect label="Was the investigation period extended by a court order?" value={f.extension_granted} onChange={(v) => updateFacts((p) => ({ ...p, extension_granted: v }))} />}
          {f.ndps && f.arrested && f.chargesheet_filed === false && commercialNdps && f.extension_granted === true && (!hasImportedFacts || editImportedFacts || !f.extended_deadline) && <Input label="Extended deadline in the court order" type="date" value={f.extended_deadline} onChange={set('extended_deadline')} />}
          <details className="rounded-xl border border-line bg-white p-3">
            <summary className="cursor-pointer text-sm font-semibold text-navy">Add optional bail grounds</summary>
            <p className="mt-2 text-xs text-muted">Skip this unless you have supporting facts or records.</p>
            <div className="mt-3 grid gap-3 sm:grid-cols-2"><Check label="No prior criminal antecedents (verify)" checked={f.no_antecedents} onChange={set('no_antecedents')} /><Check label="Fixed residence confirmed" checked={f.fixed_residence} onChange={set('fixed_residence')} /><Check label="Will cooperate with investigation/trial" checked={f.cooperating} onChange={set('cooperating')} /><Check label="Trial delayed / unlikely to end soon" checked={f.trial_delay} onChange={set('trial_delay')} /><Check label="Petitioner denies the allegations" checked={f.denies_allegations} onChange={set('denies_allegations')} /></div>
            <div className="mt-3 space-y-3"><Input label="Criminal antecedents, if any" value={f.antecedents} onChange={set('antecedents')} /><Input label="Earlier bail applications / outcomes" value={f.earlier_bail} onChange={set('earlier_bail')} />{f.ndps && commercialNdps && <Input label="Facts supporting section 37 grounds" value={f.s37_basis} onChange={set('s37_basis')} />}</div>
          </details>
        </div>}

        {factStep === 3 && <div className="space-y-3 rounded-xl bg-cream p-4 text-sm">
          <p><b>Petitioner:</b> {f.petitioner_name || 'Not entered'} {f.accused_no && `(Accused ${f.accused_no})`}</p>
          <p><b>Case:</b> {f.police_station || 'Police station not entered'} ? Crime {f.crime_no || '?'}/{f.crime_year || '?'}</p>
          <p><b>Sections:</b> {f.sections || 'Not entered'}</p>
          <p><b>Status:</b> {f.arrested === true ? `Arrested${f.arrest_date ? ` on ${f.arrest_date}` : ''}` : f.arrested === false ? 'Not arrested' : 'Arrest status not confirmed'} ? {f.chargesheet_filed === true ? 'Charge sheet filed' : f.chargesheet_filed === false ? 'Charge sheet not filed' : 'Charge sheet status not confirmed'}</p>
          {f.ndps && <p><b>NDPS:</b> {f.substance || 'Substance not entered'} ? {f.grams || 'Quantity not entered'} g</p>}
          <p><b>Authorities selected:</b> {selected.length}</p>
          <p className="text-muted">Check names, sections, dates, and quantities against the original record. Missing details will remain marked for completion in the draft.</p>
          {requiredMissing.length > 0 && <div className="rounded-xl border border-warn/30 bg-warn/10 p-3 text-sm text-warn"><p>To continue, confirm: {requiredMissing.map((x) => x.label).join(', ')}.</p><button type="button" className="mt-2 font-semibold underline" onClick={() => setFactStep(requiredMissing[0].step)}>Go to missing details</button></div>}
          <button className={`${btn} w-full`} onClick={generate} disabled={busy || requiredMissing.length > 0}>{busy ? 'Preparing draft...' : 'Generate petition draft'}</button>
        </div>}
        <div className="mt-4 flex justify-between gap-2"><button type="button" className="rounded-lg border border-line px-4 py-2 text-sm disabled:opacity-40" onClick={() => setFactStep((i) => Math.max(0, i - 1))} disabled={factStep === 0}>Back</button><button type="button" className="rounded-lg bg-navy px-4 py-2 text-sm text-white disabled:opacity-40" onClick={() => setFactStep((i) => Math.min(3, i + 1))} disabled={factStep === 3}>Continue</button></div>
        {formSaveStatus && <p className="text-xs text-muted" role="status">{formSaveStatus}</p>}
      </section>}

      {draft && <section ref={outputRef} id="petition-output" className="petition-output space-y-4">
        {err && <p className="rounded-lg bg-bad/10 px-3 py-2 text-bad">{err}</p>}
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
              {!showFacts && <button type="button" className="rounded-lg border border-line px-4 py-2 text-sm" onClick={() => setShowFacts(true)}>Back to details</button>}
              <button type="button" className="rounded-lg border border-gold px-4 py-2 text-sm font-semibold text-gold print:hidden" disabled={!draft.guard.ok} onClick={printPdf}>Print / Save as PDF</button>
              <button
                className={`ml-auto rounded-lg border px-4 py-2 text-sm font-medium ${editing ? 'border-gold bg-gold text-white' : 'border-gold text-gold'}`}
                onClick={() => setEditing(!editing)}
              >
                {editing ? 'Done editing' : 'Edit draft'}
              </button>
              <button className={btn} onClick={() => dl('petition')} disabled={!draft.guard.ok} title={!draft.guard.ok ? 'Resolve citation and source issues before export.' : ''}>
                Petition (DOCX)
              </button>
              <button className={btn} onClick={() => dl('note')} disabled={!draft.guard.ok} title={!draft.guard.ok ? 'Resolve citation and source issues before export.' : ''}>
                Note and objections (DOCX)
              </button>
            </div>

            <details className="rounded-lg border border-line bg-white px-3 py-2">
              <summary className="cursor-pointer text-sm font-medium text-navy">DOCX privacy details</summary>
              <p className="mt-2 text-xs text-muted">
                {vaultCase && vaultPw
                  ? 'The DOCX can restore real names from the local vault. Names are restored only in the file, never on this screen.'
                  : 'No vault is connected. The DOCX will keep tokens like [ACCUSED_1]. Enter a vault password on the Case papers screen to restore names.'}
              </p>
            </details>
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
      </section>}
    </main>
  )
}
