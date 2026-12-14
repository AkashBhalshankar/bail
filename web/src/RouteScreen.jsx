import { useEffect, useState } from 'react'
import { getRoute, getSubstances } from './api'
import { DeadlineChip, QuantityMeter, RouteCard } from './components'

const field = 'w-full rounded-lg border border-line bg-white px-3 py-2'

export default function RouteScreen() {
  const [subs, setSubs] = useState({})
  const [f, setF] = useState({
    arrested: true,
    bailable: false,
    chargesheet_filed: false,
    arrest_date: '',
    substance: 'ganja',
    grams: 3000,
    ndps: true,
  })
  const [res, setRes] = useState(null)
  const [err, setErr] = useState('')
  const set = (k, v) => setF((p) => ({ ...p, [k]: v }))

  useEffect(() => {
    getSubstances().then(setSubs).catch(() => setErr('Backend not reachable'))
  }, [])

  useEffect(() => {
    const body = {
      arrested: f.arrested,
      bailable: f.bailable,
      chargesheet_filed: f.chargesheet_filed,
      arrest_date: f.arrest_date || null,
      ...(f.ndps ? { substance: f.substance, grams: Number(f.grams) } : {}),
    }
    getRoute(body)
      .then((r) => { setRes(r); setErr('') })
      .catch((e) => setErr(e.message))
  }, [f])

  const q = subs[f.substance]

  return (
    <>
      <main className="mx-auto grid max-w-5xl gap-6 p-6 md:grid-cols-2">
        <section className="space-y-4 rounded-xl border border-line bg-card p-5">
          <h2 className="font-serif text-lg text-navy">Case details</h2>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={f.arrested} onChange={(e) => set('arrested', e.target.checked)} />
            Arrested
          </label>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={f.bailable} onChange={(e) => set('bailable', e.target.checked)} />
            Bailable offence
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={f.chargesheet_filed}
              onChange={(e) => set('chargesheet_filed', e.target.checked)}
            />
            Charge sheet filed
          </label>
          <label className="block">
            <span className="text-sm text-muted">Arrest date</span>
            <input type="date" className={field} value={f.arrest_date} onChange={(e) => set('arrest_date', e.target.value)} />
          </label>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={f.ndps} onChange={(e) => set('ndps', e.target.checked)} />
            NDPS case
          </label>
          {f.ndps && (
            <div className="grid grid-cols-2 gap-3">
              <label className="block">
                <span className="text-sm text-muted">Substance</span>
                <select className={field} value={f.substance} onChange={(e) => set('substance', e.target.value)}>
                  {Object.keys(subs).map((s) => (
                    <option key={s}>{s}</option>
                  ))}
                </select>
              </label>
              <label className="block">
                <span className="text-sm text-muted">Quantity (grams)</span>
                <input type="number" min="0" className={field} value={f.grams} onChange={(e) => set('grams', e.target.value)} />
              </label>
            </div>
          )}
        </section>

        <section className="space-y-4">
          {err && <p className="rounded-lg bg-bad/10 px-3 py-2 text-bad">{err}</p>}
          {res && (
            <>
              <DeadlineChip daysLeft={res.default_bail_days_left} limit={res.default_bail_limit_days} />
              <RouteCard r={res} />
              {f.ndps && q && res.category && (
                <div className="rounded-xl border border-line bg-card p-5">
                  <p className="mb-2 text-xs uppercase text-muted">Quantity</p>
                  <QuantityMeter grams={Number(f.grams)} small={q.small} commercial={q.commercial} category={res.category} />
                </div>
              )}
            </>
          )}
        </section>
      </main>
    </>
  )
}
