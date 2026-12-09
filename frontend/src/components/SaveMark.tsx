import { useEffect, useState } from 'react'
import { useStudio } from '../store'

const ago = (ms: number) => {
  const s = Math.max(0, Math.round((Date.now() - ms) / 1000))
  if (s < 10) return 'just now'
  if (s < 60) return `${s}s ago`
  if (s < 3600) return `${Math.floor(s / 60)} min ago`
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`
  return new Date(ms).toLocaleDateString([], { month: 'short', day: 'numeric' })
}

// "Saved · 2 min ago": changes save automatically a moment after every edit
export default function SaveMark() {
  const { saveState, savedAt, project } = useStudio()
  const [, tick] = useState(0)
  useEffect(() => { const t = setInterval(() => tick((x) => x + 1), 15000); return () => clearInterval(t) }, [])
  const at = savedAt || (project?.updated ? project.updated * 1000 : 0)
  const full = at ? new Date(at).toLocaleString() : ''
  return (
    <span className={'savemark ' + saveState} title={saveState === 'error' ? 'The last change could not be saved. Check that the backend is running.' : `Changes are saved automatically.${full ? ' Last saved ' + full : ''}`}>
      <i className="dot" />
      {saveState === 'saving' ? 'Saving…' : saveState === 'error' ? 'Not saved' : <>Autosaved{at ? <span className="dim"> · {ago(at)}</span> : null}</>}
    </span>
  )
}
