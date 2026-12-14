import { useEffect, useState } from 'react'
import MaskScreen from './MaskScreen'
import PetitionScreen from './PetitionScreen'
import ResearchScreen from './ResearchScreen'
import RouteScreen from './RouteScreen'

const TABS = [
  ['route', 'Bail route'],
  ['research', 'Research'],
  ['petition', 'Petition'],
  ['mask', 'Case and mask'],
]

const load = () => {
  try {
    return JSON.parse(localStorage.getItem('authorities') || '[]')
  } catch {
    return []
  }
}

function Tray({ selected, onRemove }) {
  const [open, setOpen] = useState(false)
  if (!selected.length) return null
  return (
    <div className="fixed inset-x-0 bottom-0 z-10 flex justify-center p-3">
      <div className="w-full max-w-xl rounded-xl border border-gold bg-card shadow-lg">
        <button onClick={() => setOpen(!open)} className="flex w-full items-center justify-between px-4 py-3 font-medium text-navy">
          <span>{selected.length} selected for petition</span>
          <span className="text-sm text-gold">{open ? 'Hide' : 'Show'}</span>
        </button>
        {open && (
          <ol className="max-h-64 space-y-2 overflow-auto border-t border-line px-4 py-3 text-sm">
            {selected.map((s, i) => (
              <li key={s.id} className="flex items-start justify-between gap-3">
                <span>
                  <b>[{i + 1}]</b> {s.name}
                  <span className="text-muted"> {s.cite}</span>
                </span>
                <button onClick={() => onRemove(s)} className="text-bad underline">
                  remove
                </button>
              </li>
            ))}
          </ol>
        )}
      </div>
    </div>
  )
}

export default function App() {
  const [tab, setTab] = useState('route')
  const [selected, setSelected] = useState(load)
  const [caseFacts, setCaseFacts] = useState(null)

  useEffect(() => localStorage.setItem('authorities', JSON.stringify(selected)), [selected])

  const toggle = (c) =>
    setSelected((s) =>
      s.some((x) => x.id === c.id)
        ? s.filter((x) => x.id !== c.id)
        : [...s, { id: c.id, name: c.name, cite: c.citation_alt || c.citation || '' }],
    )

  return (
    <div className="min-h-screen">
      <header className="flex items-center gap-6 bg-navy px-6 py-4 text-cream">
        <h1 className="font-serif text-xl">Advocate Bail Assistant</h1>
        <nav className="flex gap-1">
          {TABS.map(([id, label]) => (
            <button
              key={id}
              onClick={() => setTab(id)}
              className={`rounded-md px-3 py-1 text-sm ${tab === id ? 'bg-gold text-white' : 'text-cream/80 hover:bg-white/10'}`}
            >
              {label}
            </button>
          ))}
        </nav>
      </header>
      {tab === 'route' && <RouteScreen />}
      {tab === 'research' && <ResearchScreen selected={selected} onPick={toggle} />}
      {tab === 'petition' && <PetitionScreen selected={selected} caseFacts={caseFacts} />}
      {tab === 'mask' && (
        <MaskScreen
          onUseFacts={(f) => {
            setCaseFacts(f)
            setTab('petition')
          }}
        />
      )}
      <Tray selected={selected} onRemove={toggle} />
    </div>
  )
}
