import React from 'react'
import './theme'
import ReactDOM from 'react-dom/client'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import '@fontsource/mozilla-text/400.css'
import '@fontsource/mozilla-text/500.css'
import '@fontsource/mozilla-text/600.css'
import '@fontsource/mozilla-text/700.css'
import '@xyflow/react/dist/style.css'
import './styles.css'
import AccessHost from './components/AccessGate'
import Landing from './pages/Landing'
import Studio from './pages/Studio'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/studio/:projectId" element={<Studio />} />
      </Routes>
      <AccessHost />
    </BrowserRouter>
  </React.StrictMode>,
)
