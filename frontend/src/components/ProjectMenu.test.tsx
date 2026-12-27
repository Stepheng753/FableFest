import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { stubApi } from '../test/server'
import ProjectMenu from './ProjectMenu'

const projects = { body: [{ id: 'p1', name: 'Bear film', file_count: 3 }] }

async function openMenu(canEdit: boolean) {
  render(<MemoryRouter><ProjectMenu canEdit={canEdit} onError={vi.fn()} /></MemoryRouter>)
  await userEvent.click(screen.getByRole('button', { name: /Projects/ }))
  await screen.findByText('Bear film')
}

describe('ProjectMenu', () => {
  it('lists projects without a delete button for visitors', async () => {
    stubApi({ 'GET /api/projects': projects })
    await openMenu(false)
    expect(screen.getByText('3 files')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Delete Bear film' })).not.toBeInTheDocument()
  })

  it('does not delete when the confirmation is declined', async () => {
    const fetchMock = stubApi({ 'GET /api/projects': projects })
    vi.spyOn(window, 'confirm').mockReturnValue(false)
    await openMenu(true)
    await userEvent.click(screen.getByRole('button', { name: 'Delete Bear film' }))
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })
})
