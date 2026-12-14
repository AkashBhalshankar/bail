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
  return (
    <div className="rounded-xl border border-line bg-card p-5 shadow-sm">
      <p className="text-xs uppercase text-muted">Bail route</p>
      <h2 className="mt-1 font-serif text-2xl text-navy">{r.label}</h2>
      <p className="mt-1">
        BNSS <b>{r.bnss}</b> <span className="text-muted">(CrPC {r.crpc})</span>
      </p>
      {r.category && (
        <div
          className={`mt-3 rounded-lg px-3 py-2 text-sm font-medium ${
            r.s37 ? 'bg-bad/10 text-bad' : 'bg-ok/10 text-ok'
          }`}
        >
          {r.s37
            ? 'Section 37 NDPS applies: twin conditions, higher bar for bail.'
            : 'Section 37 NDPS does not apply.'}
        </div>
      )}
      <p className="mt-3 text-sm text-muted">
        Default bail limit: {r.default_bail_limit_days} days. In custody: {r.days_in_custody} days.
      </p>
    </div>
  )
}
