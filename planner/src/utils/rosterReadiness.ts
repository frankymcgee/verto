import { createResource } from 'frappe-ui'

export type ReadinessScope = {
  project: string
  site: string
  start_date: string
  end_date: string
}

export type Readiness = {
  status: string
  inactive: boolean
  requirements: { name: string; credential: string; kind: string; site?: string; status: string; expiry_date?: string }[]
}

export type RosterShift = {
  custom_project?: string
  shift_location?: string
  start_date?: string
  end_date?: string | null
}

type ReadinessResult = Record<string, Readiness>
const batchSize = 50
const warmScopes = new Map<string, {
  expires: number
  employees: string[]
  request: Promise<ReadinessResult>
}>()

function scopeKey(scope: ReadinessScope) {
  return JSON.stringify([scope.project, scope.site, scope.start_date, scope.end_date])
}

async function requestReadiness(scope: ReadinessScope, employees: string[]): Promise<ReadinessResult> {
  const request = createResource({ url: 'verto.api.mobilisation.get_assignment_readiness' })
  return await request.submit({ ...scope, employees })
}

export function warmRosterReadiness(shifts: Iterable<[string, RosterShift]>) {
  // Keep startup work bounded, especially in the annual roster.
  const groups = new Map<string, { scope: ReadinessScope; employees: Set<string> }>()
  for (const [employee, shift] of shifts) {
    const { custom_project, shift_location, start_date, end_date } = shift
    if (!custom_project || !start_date || !end_date) continue
    const scope = { project: custom_project, site: shift_location || '', start_date, end_date }
    const key = scopeKey(scope)
    if (!groups.has(key) && groups.size < 4) groups.set(key, { scope, employees: new Set() })
    const group = groups.get(key)
    if (group && group.employees.size < batchSize) group.employees.add(employee)
  }

  for (const [key, { scope, employees }] of groups) {
    if (warmScopes.has(key) || warmScopes.size >= 4) continue
    const ids = [...employees]
    const request = requestReadiness(scope, ids)
    const entry = { expires: Date.now() + 30_000, employees: ids, request }
    warmScopes.set(key, entry)
    const remove = () => { if (warmScopes.get(key) === entry) warmScopes.delete(key) }
    setTimeout(remove, 30_000)
    void request.catch(remove)
  }
}

export async function checkRosterReadiness(
  scope: ReadinessScope,
  employees: string[],
  onBatch: (result: ReadinessResult) => void,
  isCurrent: () => boolean,
) {
  const key = scopeKey(scope)
  const warm = warmScopes.get(key)
  let remaining = employees
  if (warm && warm.expires > Date.now()) {
    warmScopes.delete(key)
    try {
      const cached = await warm.request
      if (!isCurrent()) return
      const requested = new Set(employees)
      onBatch(Object.fromEntries(Object.entries(cached).filter(([employee]) => requested.has(employee))))
      const checked = new Set(warm.employees)
      remaining = employees.filter(employee => !checked.has(employee))
    } catch {
      // An interactive check can retry a failed background request.
    }
  }
  for (let index = 0; index < remaining.length && isCurrent(); index += batchSize) {
    const result = await requestReadiness(scope, remaining.slice(index, index + batchSize))
    if (isCurrent()) onBatch(result)
  }
}
