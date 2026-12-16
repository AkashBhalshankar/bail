import { useEffect, useState } from 'react'
import { analyzeMaskedCase, applyMask, deleteCase, detectPII, extractFacts, getAgentStatus, listCases, saveCase, unmaskText, uploadDoc } from './api'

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
const SAMPLE =
  'Raju Kumar S/o Venkat Rao, R/o H.No 4-5-6, Miyapur Colony, Hyderabad, aged 30 years, was arrested near Miyapur X Road on 14/02/2026 with 3 kg ganja. Complainant Mahesh Reddy, phone 9876543210. Section 20(b)(ii)(B) NDPS.'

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
  arrested: 'Currently arrested',
  bailable: 'Offence is bailable',
  before_magistrate: 'Application before Magistrate',
}
const PROCESS_STEPS = ['Reading', 'Masking', 'Extracting', 'Ready']

function ProcessingProgress({ stage }) {
  if (!['reading', 'masking', 'extracting', 'ready'].includes(stage)) return null
  const active = PROCESS_STEPS.findIndex((name) => name.toLowerCase() === stage)
  return (
    <div className="process-progress" role="status" aria-label={`Document processing: ${PROCESS_STEPS[active]}`}>
      {PROCESS_STEPS.map((label, index) => (
        <div key={label} className={`process-step ${index < active ? 'complete' : ''} ${index === active ? 'active' : ''}`}>
          <span className="process-dot">{index < active ? '✓' : `0${index + 1}`}</span>
          <span>{label}</span>
        </div>
      ))}
    </div>
  )
}

export default function MaskScreen({ onUseFacts, selected = [], onPickAuthority = () => {}, caseId, onCaseIdChange, password, onPasswordChange }) {
  const [text, setText] = useState(SAMPLE)
  const [res, setRes] = useState(null)
  const [showReal, setShowReal] = useState(false)
  const [llm, setLlm] = useState('')
  const [unmasked, setUnmasked] = useState(null)
  const [err, setErr] = useState('')
  const [formNotice, setFormNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [processingStage, setProcessingStage] = useState('idle')
  const [upInfo, setUpInfo] = useState(null)
  const [cases, setCases] = useState([])
  const [facts, setFacts] = useState(null)
  const [reviewer, setReviewer] = useState(() => localStorage.getItem('advocate') || '')
  const [saved, setSaved] = useState('')
  const [agentStatus, setAgentStatus] = useState(null)
  const [agentResult, setAgentResult] = useState(null)

  useEffect(() => {
    listCases().then(setCases)
    getAgentStatus().then(setAgentStatus).catch(() => setAgentStatus({ ready: false, message: 'Could not reach the local agent service.' }))
  }, [])

  const run = (fn) => async () => {
    setBusy(true)
    setErr('')
    try {
      await fn()
    } catch (e) {
      setErr(e.message)
      setProcessingStage('error')
    } finally {
      setBusy(false)
    }
  }

  const prepareCase = run(async () => {
    setProcessingStage('masking')
    const detected = (await detectPII(text)).hits || []
    const masked = await applyMask({
      text,
      items: detected.map((h) => ({ kind: h.kind, value: h.text, alias_of: h.alias_of })),
      case_id: caseId,
      password,
    })
    setRes(masked)
    setShowReal(false)
    setAgentResult(null)
    setProcessingStage('extracting')
    const extracted = (await extractFacts(masked.masked)).facts
    const reviewed = Object.fromEntries(Object.entries(extracted).map(([k, v]) => [k, { ...v, value: String(v.value), review: null }]))
    reviewed.arrested = { value: reviewed.arrest_date?.value ? 'true' : '', evidence: reviewed.arrest_date?.value ? `Arrest date extracted: ${reviewed.arrest_date.value}` : 'Confirm arrest status from the record.', requires_confirmation: true, review: null }
    reviewed.chargesheet_filed ||= { value: '', evidence: 'Confirm charge-sheet status from the latest case record.', review: null }
    reviewed.bailable = { value: '', evidence: 'Advocate must confirm this from the charged sections and applicable Act.', review: null }
    reviewed.before_magistrate = { value: '', evidence: 'Choose the court handling this bail application.', review: null }
    setFacts(reviewed)
    setSaved('')
    setProcessingStage('ready')
  })

  const startPrepare = () => {
    if (!caseId.trim() || !password) {
      setFormNotice(!caseId.trim() ? 'Enter a case ID to continue.' : 'Enter a vault password to encrypt the original details.')
      return
    }
    setFormNotice('')
    prepareCase()
  }

  const unmask = run(async () => {
    setUnmasked(await unmaskText({ text: llm, case_id: caseId, password }))
  })

  const upload = (file) => {
    setProcessingStage('reading')
    return run(async () => {
      const d = await uploadDoc(file)
      setText(d.text)
      setUpInfo({ name: file.name, engine: d.engine, method: d.method, pages: d.pages, warnings: Array.isArray(d.warnings) ? d.warnings : [], chars: d.chars })
      setRes(null)
      setFacts(null)
      setAgentResult(null)
      setProcessingStage('fileReady')
    })()
  }

  const firstToken = (kind) => res.tokens.find((t) => t.kind === kind)?.token || ''

  const pendingFacts = facts ? Object.entries(facts).filter(([_, v]) => v.value !== '' && v.value != null && (!v.review?.confirmed || v.review?.advocate !== reviewer.trim())) : []
  const factTotal = facts ? Object.values(facts).filter((v) => v.value !== '' && v.value != null).length : 0
  const reviewedTotal = factTotal - pendingFacts.length

  const confirmAllFacts = () => {
    const name = reviewer.trim()
    if (!name || !facts) return
    const at = new Date().toISOString()
    setFacts((current) => Object.fromEntries(Object.entries(current).map(([key, fact]) => [key, {
      ...fact,
      review: fact.value !== '' && fact.value != null ? { confirmed: true, advocate: name, at } : fact.review,
    }])))
  }

  const flat = () => {
    const out = Object.fromEntries(Object.entries(facts).map(([k, v]) => [k, v.value]))
    out._fact_review = Object.fromEntries(Object.entries(facts).map(([k, v]) => [k, v.review || null]))
    out.petitioner_name = out.petitioner_name || firstToken('ACCUSED')
    out.address = out.address || firstToken('ADDRESS')
    out._case_id = caseId
    return out
  }

  const runAgents = run(async () => {
    await saveCase(caseId, { password, masked_text: res.masked, facts: flat() })
    const result = await analyzeMaskedCase({
      case_id: caseId,
      password,
      masked_text: res.masked,
      facts: flat(),
    })
    setAgentResult(result)
    setSaved('Masked case facts and analysis trace saved encrypted on this computer.')
  })

  const save = run(async () => {
    await saveCase(caseId, { password, masked_text: res.masked, facts: flat() })
    setSaved('Saved encrypted with the vault password: masked text, reviewed facts, and metadata-only audit history.')
    listCases().then(setCases)
  })

  const remove = run(async () => {
    if (!window.confirm(`Delete case ${caseId}, its vault and saved facts? This cannot be undone. Masked tokens in files you already exported can no longer be unmasked.`)) return
    await deleteCase(caseId, password)
    setRes(null)
    setFacts(null)
    setAgentResult(null)
    setSaved('Case deleted.')
    listCases().then(setCases)
  })

  return (
    <main className={`case-workspace mx-auto grid max-w-6xl gap-6 p-6 ${res ? 'grid-cols-1' : 'lg:grid-cols-2'}`}>
      {(busy || processingStage === 'ready') && <ProcessingProgress stage={processingStage} />}
      <section className={`space-y-4 ${res ? 'hidden' : ''}`}>
        <div className="rounded-xl border border-line bg-card p-5">
          <h2 className="font-serif text-lg text-navy">Add case papers</h2>
          <label
            className="upload-dropzone mt-4"
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault()
              if (e.dataTransfer.files[0]) upload(e.dataTransfer.files[0])
            }}
          >
            <input
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.tif,.tiff,.docx,.txt"
              className="upload-input"
              aria-label="Choose FIR or case document"
              onChange={(e) => e.target.files[0] && upload(e.target.files[0])}
            />
            <span className="upload-icon" aria-hidden="true">
              <svg viewBox="0 0 24 24" fill="none"><path d="M12 16V4m0 0L7.5 8.5M12 4l4.5 4.5M5 14v5h14v-5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
            </span>
            <span className="upload-title">{upInfo?.name || 'Choose a case file'}</span>
            <span className="upload-action">Browse files</span>
            <span className="upload-help">FIR, arrest memo, remand report or charge sheet</span>
            <span className="upload-formats">PDF · DOCX · TXT · JPG · PNG · TIFF</span>
          </label>
          {upInfo && (
            <details className="mt-2 text-xs text-muted">
              <summary className="cursor-pointer">File reading details</summary>
              <p className="mt-1">{upInfo.name}: {upInfo.pages} page(s), {upInfo.chars} characters, read by {upInfo.method}{upInfo.engine ? ` (${upInfo.engine})` : ''}.</p>
              {upInfo.method !== 'text' && upInfo.method !== 'plain' && <p className="mt-1 text-warn">OCR can misread text. Check the extracted text before continuing.</p>}
              {upInfo.warnings.map((w) => <p key={w} className="mt-1 text-warn">{w}</p>)}
            </details>
          )}
          <details className="mt-4">
            <summary className="cursor-pointer text-sm font-medium text-muted">View or edit extracted text</summary>
            <textarea className={`${field} mt-3 h-40 font-serif`} value={text} onChange={(e) => {
              setText(e.target.value)
              setRes(null)
              setFacts(null)
              setAgentResult(null)
              setProcessingStage('fileReady')
            }} />
          </details>
          <div className="mt-5 grid gap-3 sm:grid-cols-2">
            <label className="block">
              <span className="text-sm text-muted">Case ID (generated for you)</span>
              <input className={field} list="case-ids" value={caseId} onChange={(e) => onCaseIdChange(e.target.value)} />
              <datalist id="case-ids">{cases.map((c) => <option key={c.id} value={c.id} />)}</datalist>
            </label>
            <label className="block">
              <span className="text-sm text-muted">Vault password (required)</span>
              <input type="password" className={field} value={password} onChange={(e) => { onPasswordChange(e.target.value); setFormNotice('') }} />
            </label>
          </div>
          <p className="mt-2 text-xs text-muted">Personal details are masked in bulk. Original values stay in an encrypted vault on this computer.</p>
          <button className={`${btn} mt-3 w-full sm:w-auto`} onClick={startPrepare} disabled={busy || !text.trim()}>
            {busy ? 'Masking document and extracting facts…' : 'Mask document & show case facts'}
          </button>
          {formNotice && <p className="mt-2 text-sm text-warn" role="alert">{formNotice}</p>}
          {cases.some((c) => c.id === caseId) && (
            <button className="ml-3 mt-3 rounded-lg border border-bad px-4 py-2 text-sm font-medium text-bad" onClick={remove} disabled={busy || !password}>
              Delete saved case
            </button>
          )}
        </div>

      </section>

      <section className="case-step-content space-y-4">
        {err && <p className="col-span-full rounded-lg bg-bad/10 px-3 py-2 text-bad">{err}</p>}

        {res && (
          <section className="fact-review-panel">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div><p className="text-xs font-bold uppercase tracking-wider text-gold">Quick review</p><h2 className="mt-1 font-serif text-xl text-navy">Extracted case facts</h2><p className="mt-1 text-sm text-muted">Check each value against its source page.</p></div>
              <span className={`fact-count ${pendingFacts.length ? 'pending' : 'complete'}`}>{reviewedTotal}/{factTotal} checked</span>
            </div>
            <div className="fact-progress" role="progressbar" aria-label="Facts reviewed" aria-valuenow={reviewedTotal} aria-valuemin="0" aria-valuemax={factTotal || 1}><span style={{ width: `${factTotal ? reviewedTotal / factTotal * 100 : 0}%` }} /></div>
            {facts && <>
              <label className="mt-4 block max-w-sm"><span className="text-sm font-medium text-muted">Reviewing advocate</span><input className={`${field} mt-1`} value={reviewer} onChange={(e) => { setReviewer(e.target.value); localStorage.setItem('advocate', e.target.value) }} placeholder="Enter your name" /></label>
              {pendingFacts.length > 0 ? <div className="mt-3 flex flex-wrap items-center gap-2"><p className="text-sm text-muted">{pendingFacts.length} to review</p><button type="button" className="rounded-full border border-gold px-3 py-1.5 text-xs font-semibold text-gold disabled:opacity-50" disabled={!reviewer.trim()} onClick={confirmAllFacts}>Confirm all after checking</button></div> : <p className="fact-success mt-4">? Review complete ? your bail plan is ready.</p>}
              {Object.keys(facts).length === 0 && <p className="mt-3 text-sm text-warn">No facts found. Fill them in the Petition tab.</p>}
              <div className="mt-4 grid gap-3 md:grid-cols-2">
                {Object.entries(facts).map(([k, v], index) => {
                  const confirmed = v.value === '' || v.value == null || (!!v.review?.confirmed && v.review?.advocate === reviewer.trim())
                  return <article key={k} className={`fact-card ${confirmed ? 'fact-confirmed' : ''}`} style={{ animationDelay: `${Math.min(index, 6) * 35}ms` }}>
                    <div className="flex items-center justify-between gap-2"><span className="text-xs font-bold uppercase tracking-wide text-muted">{FACT_LABEL[k] || k}</span><span className={`fact-status ${confirmed ? 'done' : ''}`}>{confirmed ? '? Checked' : 'Needs review'}</span></div>
                    {['arrested', 'chargesheet_filed', 'bailable', 'before_magistrate'].includes(k) ? <select className={`${field} mt-2`} value={v.value} onChange={(e) => { setFacts((old) => ({ ...old, [k]: { ...old[k], value: e.target.value, review: null } })); setAgentResult(null) }}><option value="">Confirm from the record</option><option value="true">Yes</option><option value="false">No</option></select> : <input className={`${field} mt-2`} value={v.value} onChange={(e) => { setFacts((old) => ({ ...old, [k]: { ...old[k], value: e.target.value, review: null } })); setAgentResult(null) }} />}
                    {v.evidence && <details className="mt-2 text-xs text-muted"><summary className="cursor-pointer font-medium">{v.page ? `Page ${v.page} ? view source` : 'View source snippet'}</summary><span className="mt-2 block rounded-lg bg-cream p-2 leading-relaxed">{v.evidence}</span></details>}
                    {v.note && <p className="mt-2 text-xs text-warn">{v.note}</p>}{v.conflict && <p className="mt-2 text-xs text-bad">Conflicting values: {v.conflict.join(', ')}. Check the original record.</p>}
                    {v.value !== '' && v.value != null && <label className={`fact-confirm ${confirmed ? 'active' : ''}`}><input type="checkbox" checked={!!v.review?.confirmed && v.review?.advocate === reviewer.trim()} disabled={!reviewer.trim()} onChange={(e) => setFacts((old) => ({ ...old, [k]: { ...old[k], review: e.target.checked ? { confirmed: true, advocate: reviewer.trim(), at: new Date().toISOString() } : null } }))} /><span>{confirmed ? `Confirmed by ${reviewer.trim()}` : 'I checked this value'}</span></label>}
                    {v.requires_confirmation && <p className="mt-2 text-[11px] text-muted">Auto-extracted ? verify against the document</p>}
                  </article>
                })}
              </div>
              <div className="mt-4 flex flex-wrap gap-2"><button className={btn} onClick={save} disabled={busy || !caseId}>Save to case</button><button className="primary-action" onClick={() => onUseFacts(flat())} disabled={!reviewer.trim() || pendingFacts.length > 0}>Next: bail plan ?</button></div>
              {saved && <p className="mt-2 text-sm text-ok">{saved}</p>}
            </>}
          </section>
        )}

        {res && (
          <div className="rounded-xl border border-line bg-card p-5">
            <h2 className="font-serif text-lg text-navy">Extracted case facts</h2>
            <p className="mt-1 text-sm text-muted">Check each populated value against its cited page, then confirm it below.</p>
            {facts && (
              <>
                <label className="mt-3 block max-w-sm"><span className="text-sm text-muted">Reviewing advocate</span><input className={field} value={reviewer} onChange={(e) => { setReviewer(e.target.value); localStorage.setItem('advocate', e.target.value) }} placeholder="Name for the encrypted review record" /></label>
                {pendingFacts.length > 0 && <p className="mt-2 rounded-lg bg-warn/10 px-3 py-2 text-sm text-warn">{pendingFacts.length} populated fact(s) still need confirmation. Agent analysis and Next are locked until reviewed.</p>}
                {pendingFacts.length > 0 && <button type="button" className="mt-2 rounded-lg border border-navy px-3 py-2 text-sm font-medium text-navy disabled:opacity-50" disabled={!reviewer.trim()} onClick={confirmAllFacts}>I checked all displayed facts against the source</button>}
                {Object.keys(facts).length === 0 && <p className="mt-3 text-sm text-warn">No facts found. Fill them in the Petition tab.</p>}
                <div className="mt-3 space-y-2">
                  {Object.entries(facts).map(([k, v]) => (
                    <label key={k} className="block">
                      <span className="text-sm text-muted">{FACT_LABEL[k] || k}</span>
                      {['arrested', 'chargesheet_filed', 'bailable', 'before_magistrate'].includes(k) ? (
                        <select
                          className={field}
                          value={v.value}
                          onChange={(e) => {
                            setFacts((p) => ({ ...p, [k]: { ...p[k], value: e.target.value, review: null } }))
                            setAgentResult(null)
                          }}
                        >
                          <option value="">Confirm from the record</option>
                          <option value="true">Yes</option>
                          <option value="false">No</option>
                        </select>
                      ) : (
                        <input
                          className={field}
                          value={v.value}
                          onChange={(e) => {
                            setFacts((p) => ({ ...p, [k]: { ...p[k], value: e.target.value, review: null } }))
                            setAgentResult(null)
                          }}
                        />
                      )}
                      {v.evidence && <details className="mt-1 text-xs text-muted"><summary className="cursor-pointer">{v.page ? `Page ${v.page} · view source snippet` : 'View source snippet'}</summary><span className="mt-1 block">{v.evidence}</span></details>}
                      {v.note && <span className="block text-xs text-warn">{v.note}</span>}
                      {v.conflict && <span className="block text-xs text-bad">Conflicting values: {v.conflict.join(', ')}. Confirm from the original record.</span>}
                      {v.value !== '' && <label className="mt-1 flex items-center gap-2 text-xs font-medium text-navy"><input type="checkbox" checked={!!v.review?.confirmed && v.review?.advocate === reviewer.trim()} disabled={!reviewer.trim()} onChange={(e) => setFacts((p) => ({ ...p, [k]: { ...p[k], review: e.target.checked ? { confirmed: true, advocate: reviewer.trim(), at: new Date().toISOString() } : null } }))} />Confirmed by {reviewer.trim() || 'named advocate'}</label>}
                      {v.requires_confirmation && <span className="block text-xs text-warn">Auto-extracted — confirm against the original document.</span>}
                    </label>
                  ))}
                </div>
                <div className="mt-3 flex flex-wrap gap-2">
                  <button className={btn} onClick={save} disabled={busy || !caseId}>
                    Save to case
                  </button>
                  <button className="primary-action" onClick={() => onUseFacts(flat())} disabled={!reviewer.trim() || pendingFacts.length > 0}>
                    Next: bail plan →
                  </button>
                </div>
                {saved && <p className="mt-2 text-sm text-ok">{saved}</p>}
              </>
            )}
          </div>
        )}

        {res && (
          <details className="rounded-xl border border-line bg-card">
            <summary className="cursor-pointer px-5 py-4 font-semibold text-navy">Optional AI analysis and local authorities</summary>
            <div className="space-y-4 px-5 pb-5">
            <p className="mt-1 text-sm text-muted">
              The case analysis stays on this computer. Agents receive only the masked text and the facts you reviewed above.
              Their suggestions need advocate verification.
            </p>
            <p className={`mt-2 text-sm ${agentStatus?.ready ? 'text-ok' : 'text-warn'}`}>
              {agentStatus ? `${agentStatus.message} ${agentStatus.model ? `Model: ${agentStatus.model}.` : ''}` : 'Checking local Ollama…'}
            </p>
            <button className={`${btn} mt-3`} onClick={runAgents} disabled={busy || !password || !caseId || !facts || pendingFacts.length > 0 || !reviewer.trim() || !res.leak.ok || !agentStatus?.ready}>
              Analyze masked case with local agents
            </button>

            {agentResult && (
              <div className="mt-5 space-y-4">
                <p className="rounded-lg bg-warn/10 px-3 py-2 text-sm text-warn">
                  Preliminary AI analysis using {agentResult.model}. Confirm every fact, legal point, and authority against the record and official report.
                </p>
                {agentResult.trace && <details className="rounded-lg border border-line bg-white px-3 py-2 text-xs text-muted"><summary className="cursor-pointer font-medium text-navy">Analysis trace (stored encrypted with the case)</summary><p className="mt-1">Ruleset {agentResult.trace.ruleset_id} · {agentResult.trace.calculated_as_of} · masked file SHA-256 {agentResult.trace.masked_document_sha256}</p><ul className="mt-1 list-inside list-disc">{agentResult.trace.authorities.map((a) => <li key={a.id}>{a.id} · verified {a.verified_at} · <a href={a.verification_url} target="_blank" rel="noreferrer" className="underline">source</a></li>)}</ul></details>}
                {agentResult.summary && <p className="whitespace-pre-wrap text-sm">{agentResult.summary}</p>}
                {agentResult.legal_context && (
                  <div className="rounded-lg border border-line bg-white p-3 text-sm">
                    <b>Rule-based checks to verify</b>
                    <p className="mt-1">
                      NDPS quantity: {agentResult.legal_context.ndps_category || 'not calculated'} · Section 37: {agentResult.legal_context.section_37_status === 'applies' ? 'applies under app rules' : agentResult.legal_context.section_37_status === 'not_triggered' ? 'not triggered under app rules' : 'needs quantity/section review'} ·
                      {' '}Default bail: {agentResult.legal_context.default_bail_due_under_app_rules === null ? 'cannot calculate from reviewed facts' : agentResult.legal_context.default_bail_due_under_app_rules ? 'period shown as expired under app rules' : 'period not shown as expired under app rules'}.
                    </p>
                    <p className="mt-1 text-muted">
                      Route: {agentResult.legal_context.route_under_app_rules || 'needs confirmed bailable/arrest status'} · These are software calculations and still need advocate verification.
                    </p>
                    <details className="mt-2 text-xs text-muted"><summary className="cursor-pointer">Rule references and official sources</summary><ul className="mt-1 list-inside list-disc">{agentResult.legal_context.accuracy?.rule_references?.map((x) => <li key={x}>{x}</li>)}</ul><ul className="mt-1 list-inside list-disc">{agentResult.legal_context.accuracy?.sources?.map((x) => <li key={x.url}><a className="underline" href={x.url} target="_blank" rel="noreferrer">{x.name}</a></li>)}</ul></details>
                  </div>
                )}
                {agentResult.analysis_warnings?.length > 0 && (
                  <div className="rounded-lg border border-bad/30 bg-bad/5 p-3 text-sm text-bad">
                    <b>Some model suggestions were withheld</b>
                    <ul className="mt-1 list-disc pl-5">{agentResult.analysis_warnings.map((x, i) => <li key={i}>{x}</li>)}</ul>
                  </div>
                )}
                {agentResult.overall_cautions?.length > 0 && (
                  <div className="rounded-lg border border-warn/30 p-3 text-sm">
                    <b>Check before relying on this analysis</b>
                    <ul className="mt-1 list-disc pl-5">{agentResult.overall_cautions.map((x, i) => <li key={i}>{x}</li>)}</ul>
                  </div>
                )}

                <div>
                  <h3 className="font-medium text-navy">Possible issues and grounds</h3>
                  {agentResult.issues.length === 0 && <p className="mt-1 text-sm text-muted">No supported issue was returned. Check the reviewed facts and try again.</p>}
                  <div className="mt-2 space-y-2">
                    {agentResult.issues.map((issue, i) => (
                      <div key={`${issue.id}-${i}`} className="rounded-lg border border-line bg-white p-3 text-sm">
                        <b>{issue.id.replaceAll('_', ' ')}</b>
                        {issue.relevance && <p className="mt-1">{issue.relevance}</p>}
                        {issue.evidence && <p className="mt-1 text-muted">Record evidence: “{issue.evidence}”</p>}
                        {issue.missing_info?.length > 0 && <p className="mt-1 text-warn">Confirm: {issue.missing_info.join('; ')}</p>}
                      </div>
                    ))}
                  </div>
                </div>

                {agentResult.grounds?.length > 0 && (
                  <div>
                    <h3 className="font-medium text-navy">Draft argument suggestions</h3>
                    <div className="mt-2 space-y-2">
                      {agentResult.grounds.map((g, i) => (
                        <div key={`${g.issue_id}-${i}`} className="rounded-lg border border-line bg-white p-3 text-sm">
                          <b>{g.heading || g.issue_id.replaceAll('_', ' ')}</b>
                          <p className="mt-1 whitespace-pre-wrap">{g.argument}</p>
                          {g.source_ids.length > 0 && (
                            <p className="mt-2 text-muted">Suggested local authorities: {g.source_ids.map((id) => agentResult.authorities.find((a) => a.id === id)?.name).filter(Boolean).join('; ')}</p>
                          )}
                          {g.weaknesses?.length > 0 && <p className="mt-1 text-warn">Weaknesses to address: {g.weaknesses.join('; ')}</p>}
                          {g.questions_for_advocate?.length > 0 && <p className="mt-1 text-warn">Questions for advocate: {g.questions_for_advocate.join('; ')}</p>}
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                <div>
                  <h3 className="font-medium text-navy">Authorities found in the local library</h3>
                  {agentResult.authorities.length === 0 && <p className="mt-1 text-sm text-muted">No matching local authorities found. Search the Research tab and choose sources manually.</p>}
                  <div className="mt-2 space-y-2">
                    {agentResult.authorities.map((a) => {
                      const picked = selected.some((x) => x.id === a.id)
                      return (
                        <div key={a.id} className="rounded-lg border border-line bg-white p-3 text-sm">
                          <div className="flex flex-wrap items-start justify-between gap-2">
                            <div>
                              <b>{a.name}</b> <span className="text-muted">{a.citation || 'Citation needs review'}</span>
                              <p className="text-xs text-muted">{[a.court, a.date].filter(Boolean).join(' · ')} · {a.side || 'side unclassified'} · {a.verified ? `Verified by ${a.verified_by || 'advocate'}` : 'Not verified'}</p>
                              {a.verification_url && <a className="text-xs text-ok underline" href={a.verification_url} target="_blank" rel="noreferrer">Open checked report</a>}
                            </div>
                            <button className="rounded-lg border border-gold px-3 py-1 text-xs font-medium text-navy" onClick={() => onPickAuthority({ id: a.id, name: a.name, citation: a.citation, citation_alt: a.citation })}>
                              {picked ? 'Remove from petition' : 'Select for petition'}
                            </button>
                          </div>
                          {a.holding && <p className="mt-2">{a.holding}</p>}
                          {a.paragraphs.map((p) => <p key={p.para_no} className="mt-2 border-l-2 border-gold pl-2 text-muted">¶{p.para_no}: {p.text}</p>)}
                        </div>
                      )
                    })}
                  </div>
                </div>

                {!agentResult.citation_guard.ok && (
                  <p className="rounded-lg bg-bad/10 px-3 py-2 text-sm text-bad">
                    Citation guard flagged the generated text: {agentResult.citation_guard.issues.map((x) => `${x.kind}: ${x.text}`).join('; ')}. Do not rely on those references.
                  </p>
                )}
                <p className="text-sm text-muted">Selected for petition: {selected.length}. Review the facts and sources, then continue to the template draft.</p>
              </div>
            )}
            </div>
          </details>
        )}

        {res && (
          <details className="rounded-xl border border-line bg-card">
            <summary className="cursor-pointer px-5 py-4 font-semibold text-navy">Unmask a model reply</summary>
            <div className="px-5 pb-5">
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
          </details>
        )}
      </section>
    </main>
  )
}
