import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach, beforeEach, vi } from 'vitest'

// no test may reach a real backend: any fetch a test did not stub fails loudly
beforeEach(() => { vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new Error('unstubbed fetch')))) })
afterEach(cleanup)
