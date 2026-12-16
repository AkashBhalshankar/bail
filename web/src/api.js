export async function getSubstances() {
  const r = await fetch('/api/substances')
  return r.json()
}

export async function getRoute(body) {
  const r = await fetch('/api/bail/route', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!r.ok) throw new Error((await r.json()).detail || 'Request failed')
  return r.json()
}

async function post(url, body) {
  const r = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  const data = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Request failed')
  return data
}

export const detectPII = (text) => post('/api/mask/detect', { text })
export const applyMask = (body) => post('/api/mask/apply', body)
export const unmaskText = (body) => post('/api/mask/unmask', body)

export async function searchJudgments({ q, tag, side }) {
  const p = new URLSearchParams({ q })
  if (tag) p.set('tag', tag)
  if (side) p.set('side', side)
  const r = await fetch(`/api/research/search?${p}`)
  if (!r.ok) throw new Error('Search failed')
  return (await r.json()).results
}

export async function getParagraph(id, n) {
  const r = await fetch(`/api/research/paragraph/${encodeURIComponent(id)}/${n}`)
  if (!r.ok) throw new Error('Paragraph not found')
  return (await r.json()).text
}

export const generateDraft = (body) => post('/api/draft/generate', body)

export async function downloadDocx(part, draft, vault) {
  const r = await fetch('/api/draft/docx', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ part, draft, ...(vault || {}) }),
  })
  if (r.status === 403) throw new Error('Wrong vault password')
  if (r.status === 404) throw new Error('No vault for this case ID')
  if (!r.ok) {
    const data = await r.json().catch(() => ({}))
    throw new Error(typeof data.detail === 'string' ? data.detail : 'Could not build the DOCX file')
  }
  const unknown = (r.headers.get('X-Unknown-Tokens') || '').split(',').filter(Boolean)
  const url = URL.createObjectURL(await r.blob())
  const a = Object.assign(document.createElement('a'), { href: url, download: `${part}.docx` })
  a.click()
  URL.revokeObjectURL(url)
  return unknown
}

export const checkDraft = (body) => post('/api/draft/check', body)

export const verifyJudgment = (body) => post('/api/research/verify', body)
export const getSemanticStatus = () => fetch('/api/research/semantic/status').then((r) => {
  if (!r.ok) throw new Error('Could not check semantic search status')
  return r.json()
})
export const buildSemanticIndex = () => post('/api/research/semantic/index', {})
export const getAgentStatus = () => fetch('/api/agents/status').then((r) => r.json())
export const analyzeMaskedCase = (body) => post('/api/agents/analyze', body)
export const getLawSourceStatus = () => fetch('/api/accuracy/law-sources').then(async (r) => {
  if (!r.ok) throw new Error('Could not load legal source status')
  return r.json()
})
export const recordLawSourceReview = (body) => post('/api/accuracy/law-sources/review', body)

export async function uploadDoc(file) {
  const fd = new FormData()
  fd.append('file', file)
  const r = await fetch('/api/docs/extract', { method: 'POST', body: fd })
  const data = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Could not read the file')
  return data
}

export const extractFacts = (text) => post('/api/facts/extract', { text })

export async function listCases() {
  const r = await fetch('/api/cases')
  return r.ok ? r.json() : []
}

export async function saveCase(id, body) {
  const put = () =>
    fetch(`/api/cases/${encodeURIComponent(id)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  let r = await put()
  if (r.status === 404) {
    await post('/api/cases', { id, password: body.password })
    r = await put()
  }
  if (r.status === 403) throw new Error('Wrong password for this case')
  if (!r.ok) throw new Error('Could not save the case')
  return r.json()
}

export async function getCase(id, password) {
  const r = await fetch(`/api/cases/${encodeURIComponent(id)}/open`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ password }),
  })
  if (r.status === 403) throw new Error('Wrong password for this case')
  if (r.status === 404) return null
  if (!r.ok) throw new Error('Could not open the saved case')
  return r.json()
}

export async function deleteCase(id, password) {
  const r = await fetch(`/api/cases/${encodeURIComponent(id)}`, {
    method: 'DELETE',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ password }),
  })
  if (r.status === 403) throw new Error('Wrong password for this case')
  if (r.status === 404) throw new Error('No such case')
  if (!r.ok) throw new Error('Could not delete the case')
}
