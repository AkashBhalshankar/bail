import { useEffect, useState } from 'react'
import MaskScreen from './MaskScreen'
import PetitionScreen from './PetitionScreen'
import ResearchScreen from './ResearchScreen'
import RouteScreen from './RouteScreen'

const STEPS = [
  ['case', 'Case papers', 'Upload & mask'],
  ['route', 'Bail plan', 'Review route'],
  ['research', 'Authorities', 'Find support'],
  ['petition', 'Petition', 'Build your draft'],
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
    <div className="authority-tray">
      <div className="tray-inner">
        <button onClick={() => setOpen(!open)} className="tray-toggle">
          <span><b>{selected.length}</b> authorities ready for your draft</span>
          <span className="tray-action">{open ? 'Hide list' : 'View list'} ↓</span>
        </button>
        {open && (
          <ol className="tray-list">
            {selected.map((s, i) => (
              <li key={s.id}>
                <span><b>[{i + 1}]</b> {s.name} <small>{s.cite}</small></span>
                <button onClick={() => onRemove(s)}>Remove</button>
              </li>
            ))}
          </ol>
        )}
      </div>
    </div>
  )
}

export default function App() {
  const [tab, setTab] = useState('case')
  const [selected, setSelected] = useState(load)
  const [caseFacts, setCaseFacts] = useState(null)
  const [vaultCaseId, setVaultCaseId] = useState(() => `CASE-${Date.now().toString(36).toUpperCase()}`)
  const [vaultPassword, setVaultPassword] = useState('')

  useEffect(() => localStorage.setItem('authorities', JSON.stringify(selected)), [selected])

  const toggle = (c) =>
    setSelected((s) =>
      s.some((x) => x.id === c.id)
        ? s.filter((x) => x.id !== c.id)
        : [...s, { id: c.id, name: c.name, cite: c.citation_alt || c.citation || '' }],
    )

  const stepIndex = STEPS.findIndex(([id]) => id === tab)

  return (
    <div className="app-shell">
      <header className="topbar">
        <a className="brand" href="#top" onClick={() => setTab('case')} aria-label="BailBuddy home">
          <span className="brand-mark">b.</span>
          <span>BailBuddy<small>YOUR CASE, STEP BY STEP</small></span>
        </a>
        <span className="local-badge"><i /> Private on this device</span>
      </header>

      <main id="top" className="workspace">
        <section className="welcome-block">
          <p className="eyebrow">LET’S GET STARTED</p>
          <h1>Make your next move <span>clear.</span></h1>
          <p className="welcome-copy">From case papers to a review-ready bail draft, all in one place.</p>
        </section>

        <nav className="stepper" aria-label="Case workflow">
          {STEPS.map(([id, label, hint], i) => (
            <button key={id} className={`step ${tab === id ? 'active' : ''} ${i < stepIndex ? 'complete' : ''}`} onClick={() => setTab(id)} aria-current={tab === id ? 'step' : undefined}>
              <span className="step-number">{i < stepIndex ? '✓' : `0${i + 1}`}</span>
              <span className="step-text"><b>{label}</b><small>{hint}</small></span>
            </button>
          ))}
        </nav>

        <section className="screen-wrap">
          {tab === 'case' && <MaskScreen selected={selected} onPickAuthority={toggle} caseId={vaultCaseId} onCaseIdChange={setVaultCaseId} password={vaultPassword} onPasswordChange={setVaultPassword} onUseFacts={(f) => { setCaseFacts(f); setTab('route') }} />}
          {tab === 'route' && <RouteScreen caseFacts={caseFacts} />}
          {tab === 'research' && <ResearchScreen selected={selected} onPick={toggle} caseFacts={caseFacts} />}
          {tab === 'petition' && <PetitionScreen selected={selected} caseFacts={caseFacts} vaultPassword={vaultPassword} />}
        </section>
      </main>
      <Tray selected={selected} onRemove={toggle} />
    </div>
  )
}
