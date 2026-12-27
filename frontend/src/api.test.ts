import { describe, expect, it, vi } from 'vitest'
import { api, fmtSize } from './api'
import { stubApi } from './test/server'

describe('api', () => {
  it('encodes each part of a file path', () => {
    expect(api.fileUrl('p1', 'Scenes/a b#.png')).toBe('/api/projects/p1/files/Scenes/a%20b%23.png')
  })

  it('announces an expired session and surfaces the server message', async () => {
    stubApi({ 'GET /api/projects': { status: 401, body: { detail: 'locked' } } })
    const locked = vi.fn()
    window.addEventListener('ff-locked', locked)
    await expect(api.projects()).rejects.toThrow('locked')
    expect(locked).toHaveBeenCalledOnce()
    window.removeEventListener('ff-locked', locked)
  })

  it('formats file sizes', () => {
    expect([fmtSize(5), fmtSize(2_500), fmtSize(3_200_000), fmtSize(4e9)]).toEqual(['5 B', '2.5 KB', '3.2 MB', '4.0 GB'])
  })
})
