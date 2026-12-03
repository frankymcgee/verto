import { afterEach, expect, it, vi } from 'vitest'
import { checkRosterReadiness, warmRosterReadiness } from '../src/utils/rosterReadiness'

const { submit } = vi.hoisted(() => ({ submit: vi.fn() }))
vi.mock('frappe-ui', () => ({ createResource: () => ({ submit }) }))

const scope = { project: 'Project A', site: 'Mine A', start_date: '2026-12-03', end_date: '2026-12-05' }
const ready = { status: 'Ready', inactive: false, requirements: [] }

afterEach(() => {
  submit.mockReset()
  vi.useRealTimers()
})

it('starts on roster load, then automatically checks the remaining picker options', async () => {
  vi.useFakeTimers()
  submit.mockResolvedValueOnce({ 'EMP-1': ready }).mockResolvedValueOnce({ 'EMP-2': ready })
  warmRosterReadiness([['EMP-1', { custom_project: scope.project, shift_location: scope.site,
    start_date: scope.start_date, end_date: scope.end_date }]])
  expect(submit).toHaveBeenCalledWith({ ...scope, employees: ['EMP-1'] })

  const onBatch = vi.fn()
  await checkRosterReadiness(scope, ['EMP-1', 'EMP-2'], onBatch, () => true)

  expect(submit).toHaveBeenCalledTimes(2)
  expect(submit).toHaveBeenLastCalledWith({ ...scope, employees: ['EMP-2'] })
  expect(onBatch.mock.calls).toEqual([[{ 'EMP-1': ready }], [{ 'EMP-2': ready }]])
})

it('discards late results and stops remaining batches after the schedule changes', async () => {
  let current = true
  const onBatch = vi.fn()
  submit.mockImplementation(async () => {
    current = false
    return { 'EMP-0': ready }
  })
  const employees = Array.from({ length: 51 }, (_, index) => `EMP-${index}`)
  await checkRosterReadiness(scope, employees, onBatch, () => current)
  expect(submit).toHaveBeenCalledOnce()
  expect(submit.mock.calls[0][0].employees).toHaveLength(50)
  expect(onBatch).not.toHaveBeenCalled()
})
