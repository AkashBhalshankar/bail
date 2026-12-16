import { useEffect, useMemo, useState } from 'react'
import { getRoute, getSubstances } from './api'
import { DeadlineChip, QuantityMeter, RouteCard } from './components'

const field = 'w-full rounded-lg border border-line bg-white px-3 py-2'
const readBool = (v) => v === true || String(v ?? '').toLowerCase() === 'true' ? true : v === false || String(v ?? '').toLowerCase() === 'false' ? false : null

function Question({ label, value, onChange }) {
  return (
    <fieldset className="rounded-xl border border-line bg-white p-4">
      <legend className="px-1 text-sm font-semibold text-navy">{label}</legend>
      <div className="mt-2 flex gap-2">
        {[['true', 'Yes'], ['false', 'No']].map(([v, title]) => (
          <button key={v} type="button" aria-pressed={String(value) === v} onClick={() => onChange(v === 'true')} className={`rounded-lg border px-4 py-2 text-sm ${String(value) === v ? 'border-navy bg-navy text-white' : 'border-line bg-cream text-ink'}`}>
            {title}
          </button>
        ))}
      </div>
    </fieldset>
  )
}

export default function RouteScreen({ caseFacts = null }) {
  const source = caseFacts || {}
  const isNdps = Boolean(source.substance || source.ndps_sections || /ndps/i.test(`${source.sections || ''}`))
  const [subs, setSubs] = useState({})
  const [subsLoaded, setSubsLoaded] = useState(false)
  const [answers, setAnswers] = useState(() => ({
    arrested: readBool(source.arrested),
    bailable: isNdps ? false : readBool(source.bailable),
    chargesheet_filed: readBool(source.chargesheet_filed),
    before_magistrate: readBool(source.before_magistrate),
    arrest_date: source.arrest_date || '',
    substance: String(source.substance || '').toLowerCase(),
    grams: source.grams === undefined ? '' : String(source.grams),
    death_life_or_min_10yrs: readBool(source.death_life_or_min_10yrs),
    extension_granted: readBool(source.extension_granted),
    extended_deadline: source.extended_deadline || '',
  }))
  const [res, setRes] = useState(null)
  const [err, setErr] = useState('')
  const [step, setStep] = useState(0)
  const [reviewed, setReviewed] = useState(false)
  const [calculated, setCalculated] = useState(false)
  const steps = [
    { title: 'Case & offence', keys: ['arrested', 'bailable'] },
    { title: 'Arrest & dates', keys: ['chargesheet_filed', 'arrest_date', 'before_magistrate'] },
    { title: 'Offence details', keys: ['death_life_or_min_10yrs', 'substance', 'grams', 'extension_granted', 'extended_deadline'] },
  ]
  const ndpsSections = String(source.ndps_sections || '').match(/\d{1,2}[A-Z]?/g) || []
  const quantityThresholds = subs[answers.substance]
  const isSpecialCourt = isNdps && (ndpsSections.some((section) => ['19', '24', '27A'].includes(section)) || (quantityThresholds && Number(answers.grams) > quantityThresholds.small))

  useEffect(() => {
    getSubstances().then(setSubs).catch(() => setErr('Could not load substance thresholds.')).finally(() => setSubsLoaded(true))
  }, [])

  const missing = useMemo(() => {
    const list = []
    if (answers.arrested === null) list.push(['arrested', 'Has the person been arrested?'])
    if (answers.bailable === null) list.push(['bailable', 'Is the charged offence bailable?'])
    if (answers.arrested === true && answers.bailable === false) {
      if (answers.chargesheet_filed === null) list.push(['chargesheet_filed', 'Has the charge sheet been filed?'])
      if (!isSpecialCourt && answers.before_magistrate === null) list.push(['before_magistrate', 'Will this application be before a Magistrate?'])
      if (answers.chargesheet_filed === false && !answers.arrest_date) list.push(['arrest_date', 'What is the arrest date?'])
      if (answers.chargesheet_filed === false && !isNdps && answers.death_life_or_min_10yrs === null) list.push(['death_life_or_min_10yrs', 'Does the charge carry death, life, or a minimum 10-year term?'])
      if (answers.chargesheet_filed === false && isNdps && !answers.substance) list.push(['substance', 'Which substance is listed in the record?'])
      if (answers.chargesheet_filed === false && isNdps && !answers.grams) list.push(['grams', 'What quantity is recorded (grams)?'])
      const commercial = quantityThresholds && Number(answers.grams) >= quantityThresholds.commercial
      const beyondBaseLimit = answers.arrest_date && Math.floor((Date.now() - Date.parse(`${answers.arrest_date}T00:00:00Z`)) / 86400000) > 180
      const sectionHas180DayLimit = ndpsSections.some((section) => ['19', '24', '27A'].includes(section))
      if ((commercial || sectionHas180DayLimit) && beyondBaseLimit && answers.chargesheet_filed === false && answers.extension_granted === null) list.push(['extension_granted', 'Does the court order extend the investigation deadline beyond 180 days?'])
      if ((commercial || sectionHas180DayLimit) && answers.chargesheet_filed === false && answers.extension_granted === true && !answers.extended_deadline) list.push(['extended_deadline', 'What extended deadline is written in the court order?'])
    }
    return list
  }, [answers, isNdps, isSpecialCourt])

  useEffect(() => {
    if (!caseFacts || missing.length || !calculated || (isNdps && !subsLoaded)) { setRes(null); return }
    let live = true
    setErr('')
    const body = {
      arrested: answers.arrested,
      bailable: answers.bailable,
      chargesheet_filed: answers.chargesheet_filed ?? false,
      before_magistrate: isSpecialCourt ? false : answers.before_magistrate ?? false,
      arrest_date: answers.arrest_date || null,
      death_life_or_min_10yrs: answers.death_life_or_min_10yrs ?? false,
      ...(isNdps ? { substance: answers.substance, grams: Number(answers.grams), ndps_sections: ndpsSections } : {}),
      extension_granted: answers.extension_granted,
      extended_deadline: answers.extended_deadline || null,
    }
    getRoute(body).then((r) => { if (live) setRes(r) }).catch((e) => { if (live) setErr(e.message) })
    return () => { live = false }
  }, [caseFacts, answers, isNdps, missing.length, subsLoaded, calculated])

  const set = (key, value) => { setReviewed(false); setCalculated(false); setRes(null); setAnswers((prev) => ({ ...prev, [key]: value })) }
  const q = subs[answers.substance]
  const activeStep = steps[step]
  const stepMissing = missing.filter(([key]) => activeStep.keys.includes(key))
  const renderQuestion = ([key, label]) => key === 'arrest_date' || key === 'extended_deadline'
    ? <label key={key} className="block rounded-xl border border-line bg-white p-4"><span className="text-sm font-semibold text-navy">{label}</span><input type="date" className={`${field} mt-2`} value={answers[key]} onChange={(e) => set(key, e.target.value)} /></label>
    : key === 'substance'
      ? <label key={key} className="block rounded-xl border border-line bg-white p-4"><span className="text-sm font-semibold text-navy">{label}</span><select className={`${field} mt-2`} value={answers.substance} onChange={(e) => set(key, e.target.value)}><option value="">Choose substance</option>{Object.keys(subs).map((s) => <option key={s}>{s}</option>)}</select></label>
      : key === 'grams'
        ? <label key={key} className="block rounded-xl border border-line bg-white p-4"><span className="text-sm font-semibold text-navy">{label}</span><input type="number" min="0" className={`${field} mt-2`} value={answers.grams} onChange={(e) => set(key, e.target.value)} /></label>
        : <Question key={key} label={label} value={answers[key]} onChange={(v) => set(key, v)} />

  if (!caseFacts) return <main className="mx-auto max-w-3xl p-6"><section className="rounded-xl border border-line bg-card p-6"><h2 className="text-lg font-bold text-navy">Start with the case file</h2><p className="mt-2 text-sm text-muted">Upload the FIR or arrest papers first. We’ll fill what we can and ask only for missing details.</p></section></main>

  return (
    <main className="mx-auto max-w-3xl space-y-5 p-6">
      <section className="rounded-xl border border-line bg-card p-5">
        <p className="text-xs font-bold uppercase tracking-wider text-ok">Bail plan</p>
        <h2 className="mt-1 text-xl font-bold text-navy">{reviewed ? 'Review your answers' : `Step ${step + 1} of 3 ? ${activeStep.title}`}</h2>
        <p className="mt-1 text-sm text-muted">We filled what we could from the uploaded file. Answer only what is still missing.</p>
        {isNdps && !subsLoaded ? <p className="mt-4 text-sm text-muted">Checking quantity thresholds?</p> : reviewed ? <>
          <div className="mt-4 space-y-2 text-sm">{[
            ['Arrested', answers.arrested], ['Bailable offence', answers.bailable], ['Charge sheet filed', answers.chargesheet_filed],
            ['Arrest date', answers.arrest_date], ['Substance', answers.substance], ['Quantity (g)', answers.grams],
          ].filter(([, v]) => v !== null && v !== '').map(([label, value]) => <p key={label}><b>{label}:</b> {String(value)}</p>)}</div>
          {missing.length > 0 && <p className="mt-3 rounded-lg bg-warn/10 p-3 text-sm text-warn">Still needed: {missing.map(([, label]) => label).join('; ')}.</p>}
          <div className="mt-4 flex gap-2"><button type="button" className="rounded-lg border border-line px-4 py-2 text-sm" onClick={() => { setReviewed(false); setCalculated(false); setStep(0) }}>Edit answers</button><button type="button" className="rounded-lg bg-navy px-4 py-2 text-sm text-white disabled:opacity-50" disabled={missing.length > 0 || (isNdps && !subsLoaded)} onClick={() => setCalculated(true)}>{calculated ? 'Recalculate bail plan' : 'Calculate bail plan'}</button></div>
        </> : <>
          <div className="mt-4 space-y-3">{stepMissing.length ? stepMissing.map(renderQuestion) : <p className="rounded-lg bg-ok/10 px-3 py-3 text-sm text-ok">Nothing to confirm on this step; we?ll skip it if it does not apply.</p>}</div>
          <div className="mt-4 flex justify-between"><button type="button" disabled={step === 0} onClick={() => setStep((n) => Math.max(0, n - 1))} className="rounded-lg border border-line px-4 py-2 text-sm disabled:opacity-40">Back</button><button type="button" disabled={stepMissing.length > 0} onClick={() => step < steps.length - 1 ? setStep((n) => n + 1) : setReviewed(true)} className="rounded-lg bg-navy px-4 py-2 text-sm text-white disabled:opacity-50">{step < steps.length - 1 ? 'Next' : 'Review answers'}</button></div>
        </>}
      </section>

      {err && <p className="rounded-lg bg-bad/10 px-3 py-2 text-sm text-bad">{err}</p>}
      {res && <section className="space-y-4"><DeadlineChip daysLeft={res.default_bail_days_left} limit={res.default_bail_limit_days} /><RouteCard r={res} />
        {isNdps && q && res.category && <div className="rounded-xl border border-line bg-card p-5"><p className="mb-2 text-xs uppercase text-muted">Recorded quantity</p><QuantityMeter grams={Number(answers.grams)} small={q.small} commercial={q.commercial} category={res.category} /></div>}
      </section>}
    </main>
  )
}
