export function DeadlineChip({ daysLeft, limit }) {
  if (daysLeft == null) return null
  const over = daysLeft < 0
  return (
    <span className="inline-block rounded-full bg-bad px-3 py-1 text-sm font-semibold text-white">
      {over
        ? `Default bail limit (${limit}d) passed ${-daysLeft} days ago`
        : `Default bail in ${daysLeft} days`}
    </span>
  )
}

const CAT_LABEL = { small: 'Small', intermediate: 'Intermediate', commercial: 'Commercial' }

export function QuantityMeter({ grams, small, commercial, category }) {
  const max = commercial * 1.5
  const pct = (v) => Math.min(100, (v / max) * 100)
  return (
    <div>
      <div className="relative h-4 overflow-hidden rounded-full bg-line">
        <div className="absolute inset-y-0 left-0 bg-ok/60" style={{ width: `${pct(small)}%` }} />
        <div
          className="absolute inset-y-0 bg-warn/60"
          style={{ left: `${pct(small)}%`, width: `${pct(commercial) - pct(small)}%` }}
        />
        <div className="absolute inset-y-0 bg-bad/60" style={{ left: `${pct(commercial)}%`, right: 0 }} />
        <div className="absolute inset-y-0 w-1 bg-ink" style={{ left: `${pct(grams)}%` }} />
      </div>
      <div className="mt-1 flex justify-between text-xs text-muted">
        <span>0</span>
        <span>Small ≤ {small} g</span>
        <span>Commercial ≥ {commercial} g</span>
      </div>
      <p className="mt-1 text-sm">
        {grams} g: <b>{CAT_LABEL[category]}</b>
      </p>
    </div>
  )
}

export function RouteCard({ r }) {
  if (!r.route) return (
    <div className="rounded-xl border border-warn/30 bg-warn/5 p-5">
      <h2 className="font-semibold text-navy">Route needs review</h2>
      {r.missing_facts?.length > 0 && <p className="mt-2 text-sm">Confirm: {r.missing_facts.join('; ')}.</p>}
      {r.conflicts?.map((x) => <p key={x} className="mt-1 text-sm text-bad">{x}</p>)}
    </div>
  )
  return (
    <div className="rounded-xl border border-line bg-card p-5 shadow-sm">
      <p className="text-xs uppercase text-muted">Bail route</p>
      <h2 className="mt-1 font-serif text-2xl text-navy">{r.label}</h2>
      <p className="mt-1">
        BNSS <b>{r.bnss}</b> <span className="text-muted">(CrPC {r.crpc})</span>
      </p>
      {r.is_ndps && (
        <div
          className={`mt-3 rounded-lg px-3 py-2 text-sm font-medium ${
          r.s37 === true ? 'bg-bad/10 text-bad' : r.s37 === false ? 'bg-ok/10 text-ok' : 'bg-warn/10 text-warn'
          }`}
        >
          {r.s37_status === 'applies'
            ? 'NDPS Section 37 restrictions apply: the court must consider the statutory twin conditions.'
            : r.s37_status === 'not_triggered'
              ? 'Section 37 twin-condition restrictions are not triggered by the recorded quantity/sections. NDPS offences remain non-bailable.'
              : 'Section 37 status needs the quantity and NDPS sections confirmed. NDPS offences remain non-bailable.'}
        </div>
      )}
      {r.route !== 'bailable' && r.route !== 'anticipatory' && r.arrested && !r.chargesheet_filed && (
        <p className="mt-3 text-sm text-muted">
          {r.arrest_date && r.default_bail_days_left != null
            ? `Default-bail period: ${r.default_bail_limit_days} days. Custody: ${r.days_in_custody} days.`
            : 'Default-bail timing needs a confirmed arrest date and charge-sheet status.'}
        </p>
      )}
      <details className="mt-3 text-xs text-muted">
        <summary className="cursor-pointer">Accuracy and source checks</summary>
        <p className="mt-1">{r.accuracy?.notice || 'Confirm facts and current law with an advocate.'} Ruleset: {r.accuracy?.ruleset_id || 'unversioned'}; calculated {r.accuracy?.calculated_as_of || 'today'}.</p>
        <ul className="mt-1 list-inside list-disc">{(r.accuracy?.sources || []).map((s) => <li key={s.url}><a className="underline" href={s.url} target="_blank" rel="noreferrer">{s.name}</a></li>)}</ul>
      </details>
    </div>
  )
}
