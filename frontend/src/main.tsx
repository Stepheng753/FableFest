import React from 'react'
import './theme'
import ReactDOM from 'react-dom/client'
import { BrowserRouter, Route, Routes, useParams } from 'react-router-dom'
import '@fontsource/mozilla-text/400.css'
import '@fontsource/mozilla-text/500.css'
import '@fontsource/mozilla-text/600.css'
import '@fontsource/mozilla-text/700.css'
import '@xyflow/react/dist/style.css'
import './styles.css'
import AccessHost from './components/AccessGate'
import Landing from './pages/Landing'
import Studio from './pages/Studio'

// a fresh studio per project, so open file tabs and other view state never carry over when switching
function StudioRoute() {
  const { projectId } = useParams()
  return <Studio key={projectId} />
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/studio/:projectId" element={<StudioRoute />} />
      </Routes>
      <AccessHost />
    </BrowserRouter>
  </React.StrictMode>,
)
