import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import fs from 'node:fs'
import path from 'node:path'

// Backend port comes from config/app.json (never any secrets); all provider calls go through the backend.
function backendPort(): number {
  try {
    return JSON.parse(fs.readFileSync(path.resolve(__dirname, '../config/app.json'), 'utf8')).backend_port ?? 8000
  } catch {
    return 8000
  }
}

export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/api': `http://127.0.0.1:${backendPort()}` } },
})
