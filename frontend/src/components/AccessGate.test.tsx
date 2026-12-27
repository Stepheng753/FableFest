import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { stubApi } from '../test/server'
import AccessHost, { unlock } from './AccessGate'

const locked = { body: { authed: false, configured: true } }

async function openGate() {
  render(<AccessHost />)
  let result!: Promise<boolean>
  await act(async () => { result = unlock() })
  return { result }
}

describe('AccessGate', () => {
  it('lets an already signed-in visitor through without a card', async () => {
    stubApi({ 'GET /api/auth/status': { body: { authed: true, configured: true } } })
    render(<AccessHost />)
    await expect(unlock()).resolves.toBe(true)
    expect(screen.queryByLabelText('Password')).not.toBeInTheDocument()
  })

  it('signs in with the password', async () => {
    const fetchMock = stubApi({ 'GET /api/auth/status': locked, 'POST /api/auth/login': { body: { ok: true } } })
    const { result } = await openGate()
    await userEvent.type(screen.getByLabelText('Password'), 'open-sesame')
    await userEvent.click(screen.getByRole('button', { name: 'Unlock' }))
    await expect(result).resolves.toBe(true)
    expect(fetchMock).toHaveBeenCalledWith('/api/auth/login', expect.objectContaining({ body: JSON.stringify({ password: 'open-sesame' }) }))
  })

  it('shows why a wrong password was refused, and can be dismissed', async () => {
    stubApi({ 'GET /api/auth/status': locked, 'POST /api/auth/login': { status: 401, body: { detail: 'That password is not right.' } } })
    const { result } = await openGate()
    await userEvent.type(screen.getByLabelText('Password'), 'nope')
    await userEvent.click(screen.getByRole('button', { name: 'Unlock' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('That password is not right.')
    await userEvent.click(screen.getByRole('button', { name: 'Not now' }))
    await expect(result).resolves.toBe(false)
  })
})
