import { vi } from 'vitest'

/** Stubs fetch with canned JSON by "METHOD /path". Returns the mock so calls can be checked. */
export function stubApi(routes: Record<string, { status?: number; body: unknown }>) {
  const mock = vi.fn(async (url: string, init?: RequestInit) => {
    const key = `${init?.method ?? 'GET'} ${url}`
    const hit = routes[key]
    if (!hit) throw new Error(`unstubbed request: ${key}`)
    const res = new Response(JSON.stringify(hit.body), { status: hit.status ?? 200 })
    Object.defineProperty(res, 'url', { value: `http://localhost${url}` })
    return res
  })
  vi.stubGlobal('fetch', mock)
  return mock
}
