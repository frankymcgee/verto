<template>
  <table class="asset-table year-roster-table year-employee-table" :style="{
    width: `${labelWidth + days.length * dayWidth}px`,
    '--asset-label-width': `${labelWidth}px`,
    '--asset-day-width': `${dayWidth}px`,
  }">
    <colgroup>
      <col class="asset-label-col" />
      <col v-for="day in days" :key="day.date" class="asset-day-col" />
    </colgroup>
    <thead>
      <tr>
        <th rowspan="2" class="asset-label asset-heading">
          <div class="flex items-center justify-between gap-2">
            <strong class="text-xs-semibold text-gray-700">Assets</strong>
            <Button v-if="data?.can_create" size="sm" @click="openBooking()">Book asset</Button>
          </div>
          <FormControl v-model="search" type="search" placeholder="Search assets" aria-label="Search assets" class="mt-2" />
          <div class="mt-2 text-[10px] font-semibold text-gray-600">Legend</div>
          <div class="mt-1 flex flex-wrap gap-2 text-[10px] text-gray-600">
            <span v-for="kind in typeOptions" :key="kind" class="inline-flex items-center gap-1">
              <span class="size-2 rounded-full" :class="tones[kind]"></span>
              {{ kind === 'Booking' ? 'Booked' : kind }}
            </span>
          </div>
        </th>
        <slot name="months" />
      </tr>
      <tr>
        <slot name="dates" />
      </tr>
    </thead>
    <tbody>
      <tr v-if="vehicleNotice && !loading && !loadError">
        <td class="asset-label asset-notice" role="status">{{ vehicleNotice }}</td>
        <td :colspan="days.length"></td>
      </tr>
      <tr v-if="loading || loadError || !rows.length">
        <td class="asset-label px-2 py-2" role="status">
          <span v-if="loading">Loading assets…</span>
          <template v-else-if="loadError">
            Assets could not be loaded.
            <Button size="sm" @click="refresh">Retry</Button>
          </template>
          <span v-else>No matching assets or vehicles.</span>
        </td>
        <td :colspan="days.length"></td>
      </tr>
      <tr v-for="row in visibleRows" :key="row.asset.key">
        <th class="asset-label asset-name" scope="row">
          <div class="truncate text-xs-semibold text-gray-800" :title="row.asset.asset_name">{{ row.asset.asset_name }}</div>
          <div class="truncate text-[10px] text-gray-500">{{ [row.asset.name, row.asset.asset_category, blocked(row.asset) ? row.asset.status : ''].filter(Boolean).join(' · ') }}</div>
        </th>
        <td v-for="cell in row.cells" :key="cell.day.date" :colspan="cell.span" :class="dayClass(cell.day)">
          <button v-if="cell.allocation" type="button" class="asset-bar"
            :class="tones[cell.allocation.allocation_type]"
            :style="{ borderLeftColor: accentColors[cell.allocation.allocation_type] }"
            @mouseenter="showAllocationHover(row.asset, cell.allocation, $event)"
            @mousemove="emit('moveHover', $event)"
            @mouseleave="emit('leaveHover')"
            @click="emit('clearHover'); openBooking(cell.allocation)">
            {{ allocationLabel(cell.allocation) }}
          </button>
          <button v-else-if="data?.can_create" type="button" class="asset-empty"
            :aria-label="`Allocate ${row.asset.asset_name} on ${cell.day.date}`"
            @click="openBooking(null, row.asset.key, cell.day.date)">+</button>
        </td>
      </tr>
      <tr v-if="rows.length > visibleRows.length">
        <td class="asset-label p-2">
          <Button size="sm" @click="rowLimit += 40">Show more assets</Button>
        </td>
        <td :colspan="days.length"></td>
      </tr>
    </tbody>
  </table>

  <PlannerDialog v-if="draft" :open="true" :title="editing ? 'Asset allocation' : 'New asset allocation'"
    size="lg" @update:open="(open) => { if (!open && !saving) close() }">
    <form class="space-y-4 px-6 py-5" @submit.prevent="save(false)">
      <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <Select label="Asset or Vehicle" v-model="selectedResource" :options="assetOptions" :disabled="!!editing || !editable || saving" />
        <Select label="Type" v-model="draft.allocation_type" :options="typeOptions" :disabled="!editable || saving" />
        <div v-if="draft.allocation_type === 'Booking'">
          <Link doctype="Project" label="Project (optional)" title-only
            :selected-label="draft.project === editing?.project ? editing?.project_name : undefined"
            :model-value="draft.project" :filters="{ company }" :disabled="!editable || saving"
            @update:model-value="setProject" />
          <Button v-if="draft.project && editable" type="button" size="sm" class="mt-1"
            :disabled="saving" @click="setProject('')">Clear project</Button>
        </div>
        <Link v-if="draft.allocation_type === 'Booking' && draft.project" v-model="draft.task" doctype="Task"
          label="Task (optional)" :filters="{ project: draft.project }" :disabled="!editable || saving" />
        <Link v-model="draft.site" doctype="Shift Location" label="Site (optional)" :disabled="!editable || saving" />
        <FormControl v-model="draft.start_date" type="date" format="YYYY-MM-DD" label="Start Date" :disabled="!editable || saving" />
        <FormControl v-model="draft.end_date" type="date" format="YYYY-MM-DD" label="End Date" :disabled="!editable || saving" />
      </div>
      <FormControl v-model="draft.notes" type="textarea" label="Notes" :disabled="!editable || saving" />
      <p v-if="saveError" class="text-ink-red-7" role="alert">{{ saveError }}</p>
      <div class="flex flex-wrap items-center justify-end gap-2">
        <template v-if="editable && editing">
          <Button v-if="!confirmCancel" type="button" theme="red" :disabled="saving" @click="confirmCancel = true">Cancel allocation</Button>
          <Button v-else type="button" theme="red" :disabled="saving" @click="save(true)">Confirm cancellation</Button>
        </template>
        <Button type="button" :disabled="saving" @click="close">{{ editable ? 'Close' : 'Done' }}</Button>
        <Button v-if="editable" variant="solid" type="submit" :loading="saving" :disabled="saving">Save</Button>
      </div>
    </form>
  </PlannerDialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Button, FormControl, Select, createResource } from 'frappe-ui'
import Link from './Link.vue'
import PlannerDialog from './PlannerDialog.vue'
import type { HoverCard } from './YearHoverCard.vue'
import { dayjs } from '../utils'

type Day = { date: string; isWeekend: boolean; isToday: boolean; isMonthStart?: boolean }
type Asset = { name: string; asset_name: string; asset_category: string; status: string }
type Vehicle = { name: string; license_plate: string; make?: string; model?: string }
type Resource = Asset & { key: string }
type Kind = 'Booking' | 'Maintenance' | 'Unavailable'
type AllocationValues = {
  asset: string; vehicle: string; allocation_type: Kind; project: string; task: string; site: string
  start_date: string; end_date: string; notes: string
}
type Allocation = AllocationValues & { name: string; modified: string; project_name?: string }
type Dataset = { assets: Asset[]; vehicles?: Vehicle[]; vehicle_access?: boolean; allocations: Allocation[]; can_create: boolean; can_write: boolean }
type Cell = { day: Day; span: number; allocation?: Allocation }
const props = defineProps<{
  company: string
  labelWidth: number
  dayWidth: number
  days: Day[]
}>()
const emit = defineEmits<{
  showHover: [key: string, card: HoverCard, event: MouseEvent]
  moveHover: [event: MouseEvent]
  leaveHover: []
  clearHover: []
}>()
const data = ref<Dataset>()
const vehicleNotice = computed(() => {
  if (!data.value || data.value.vehicles?.length) return ''
  if (data.value.vehicle_access === false) return 'Vehicle access is required to show the Vehicle register.'
  if (data.value.vehicle_access === true) return 'No readable vehicles for this company. Check the Company on each Vehicle.'
  return ''
})
const search = ref('')
const rowLimit = ref(40)
const loading = ref(false)
const loadError = ref(false)
const saving = ref(false)
const saveError = ref('')
const confirmCancel = ref(false)
const editing = ref<Allocation | null>(null)
const draft = ref<AllocationValues>()
const editable = computed(() => editing.value ? data.value?.can_write : data.value?.can_create)
const resources = computed<Resource[]>(() => [
  ...(data.value?.assets || []).map(a => ({ ...a, key: `asset:${a.name}` })),
  ...(data.value?.vehicles || []).map(v => ({
    name: v.license_plate || v.name, asset_name: [v.make, v.model].filter(Boolean).join(' ') || v.name,
    asset_category: 'Vehicle', status: '', key: `vehicle:${v.name}`,
  })),
])
const assetOptions = computed(() => resources.value.map(a => ({
  label: `${a.asset_name} · ${a.name}`, value: a.key,
})))
const resourceKey = (a: AllocationValues) => a.vehicle ? `vehicle:${a.vehicle}` : a.asset ? `asset:${a.asset}` : ''
const selectedResource = computed({
  get: () => draft.value ? resourceKey(draft.value) : '',
  set: (key: string) => {
    if (!draft.value) return
    draft.value.asset = key.startsWith('asset:') ? key.slice(6) : ''
    draft.value.vehicle = key.startsWith('vehicle:') ? key.slice(8) : ''
  },
})
const typeOptions: Kind[] = ['Booking', 'Maintenance', 'Unavailable']
const tones: Record<Kind, string> = {
  Booking: 'bg-surface-blue-1 text-ink-blue-7',
  Maintenance: 'bg-surface-amber-1 text-ink-amber-8',
  Unavailable: 'bg-surface-gray-2 text-ink-gray-7',
}
const blocked = (asset: Asset) => ['Sold', 'Scrapped', 'In Maintenance', 'Out of Order', 'Work In Progress'].includes(asset.status)
const dayClass = (day: Day) => ({ 'asset-weekend': day.isWeekend, 'asset-month-start': day.isMonthStart })
const allocationLabel = (a: Allocation) =>
  a.allocation_type === 'Booking' ? (a.project_name || a.site || 'Booking') : a.allocation_type

const accentColors: Record<Kind, string> = {
  Booking: '#3b82f6',
  Maintenance: '#d97706',
  Unavailable: '#6b7280',
}
const badgeTones: Record<Kind, HoverCard['badgeTone']> = {
  Booking: 'blue',
  Maintenance: 'yellow',
  Unavailable: 'gray',
}

function showAllocationHover(resource: Resource, allocation: Allocation, event: MouseEvent) {
  const kind = allocation.allocation_type
  emit('showHover', `allocation:${allocation.name}`, {
    type: 'allocation',
    kicker: allocation.vehicle ? 'Vehicle allocation' : 'Asset allocation',
    title: resource.asset_name,
    subtitle: [resource.name, resource.asset_category].filter(Boolean).join(' · '),
    badge: kind,
    badgeTone: badgeTones[kind],
    accent: accentColors[kind],
    rows: [
      { label: 'Allocation', value: allocation.name },
      { label: 'Company', value: props.company },
      { label: 'Project', value: allocation.project_name || allocation.project },
      { label: 'Task', value: allocation.task },
      { label: 'Site', value: allocation.site },
      { label: 'Start date', value: dayjs(allocation.start_date).format('DD MMM YYYY') },
      { label: 'End date', value: dayjs(allocation.end_date).format('DD MMM YYYY') },
    ],
    note: allocation.notes,
  }, event)
}
let revision = 0

async function refresh() {
  const first = props.days[0]?.date
  const last = props.days.at(-1)?.date
  if (!first || !last || !props.company) return
  emit('clearHover')
  const requested = ++revision
  loading.value = true
  loadError.value = false
  try {
    const request = createResource({ url: 'verto.api.planner_assets.get_year', method: 'GET' })
    const result = await request.fetch({ company: props.company, start_date: first, end_date: last })
    if (requested === revision) data.value = result
  } catch {
    if (requested === revision) {
      data.value = undefined
      loadError.value = true
    }
  } finally {
    if (requested === revision) loading.value = false
  }
}
watch(() => [props.company, props.days[0]?.date], () => {
  data.value = undefined
  rowLimit.value = 40
  close()
  void refresh()
}, { immediate: true })

function toCells(allocations: Allocation[]): Cell[] {
  const cells: Cell[] = []
  let i = 0
  for (const a of allocations.sort((x, y) => x.start_date.localeCompare(y.start_date))) {
    while (i < props.days.length && props.days[i].date < a.start_date) {
      cells.push({ day: props.days[i++], span: 1 })
    }
    const start = i
    while (i < props.days.length && props.days[i].date <= a.end_date) i++
    if (i > start) cells.push({ day: props.days[start], span: i - start, allocation: a })
  }
  while (i < props.days.length) cells.push({ day: props.days[i++], span: 1 })
  return cells
}

const rows = computed(() => {
  const query = search.value.trim().toLowerCase()
  return resources.value.filter(a =>
    [a.name, a.asset_name, a.asset_category].some(value => value?.toLowerCase().includes(query)),
  )
})
const visibleRows = computed(() => {
  const allocations = new Map<string, Allocation[]>()
  for (const allocation of data.value?.allocations || []) {
    const key = resourceKey(allocation)
    const entries = allocations.get(key) || []
    entries.push(allocation)
    allocations.set(key, entries)
  }
  return rows.value.slice(0, rowLimit.value).map(asset => ({
    asset, cells: toCells(allocations.get(asset.key) || []),
  }))
})
watch(search, () => {
  rowLimit.value = 40
  emit('clearHover')
})

function openBooking(allocation: Allocation | null = null, key = '', date = '') {
  editing.value = allocation
  const day = date || props.days.find(d => d.isToday)?.date || props.days[0].date
  const selected = resources.value.find(row => row.key === key)
  draft.value = allocation ? { ...allocation } : {
    asset: '', vehicle: '', start_date: day, end_date: day, allocation_type: selected && blocked(selected) ? 'Unavailable' : 'Booking',
    project: '', task: '', site: '', notes: '',
  }
  if (!allocation) selectedResource.value = key
  saveError.value = ''
  confirmCancel.value = false
}

function close() {
  draft.value = undefined
  editing.value = null
  confirmCancel.value = false
}

function setProject(project: string) {
  if (!draft.value || draft.value.project === project) return
  draft.value.project = project
  draft.value.task = ''
}

async function save(cancel: boolean) {
  if (!draft.value || !editable.value || saving.value) return
  const values = { ...draft.value }
  if (!cancel && (!resourceKey(values) || !values.start_date || !values.end_date)) {
    saveError.value = 'Select a resource and dates for the allocation.'
    return
  }
  saving.value = true
  saveError.value = ''
  try {
    const request = createResource({ url: 'verto.api.planner_assets.save_allocation' })
    await request.submit({
      values, name: editing.value?.name, expected_modified: editing.value?.modified, cancel: cancel ? 1 : 0,
    })
    close()
    await refresh()
  } catch (error) {
    const failure = error as { messages?: string[]; message?: string }
    saveError.value = failure.messages?.[0] || failure.message || 'Unable to save the asset allocation.'
  } finally {
    saving.value = false
  }
}

defineExpose({ refresh })
</script>

<style scoped>
.asset-table { border-collapse: separate; border-spacing: 0; table-layout: fixed; --year-month-header-height: 64px; --year-day-header-height: 64px; }
.asset-label-col { width: var(--asset-label-width); }
.asset-day-col { width: var(--asset-day-width); }
.asset-table th, .asset-table td { border-bottom: 1px solid var(--planner-line, #e5e7eb); border-right: 1px solid var(--planner-line, #e5e7eb); }
.asset-label { position: sticky; left: 0; z-index: 10; background: var(--planner-base, white); width: var(--asset-label-width); max-width: var(--asset-label-width); text-align: left; }
.asset-heading { top: 0; z-index: 20; height: 128px; padding: 8px; }
.asset-notice { padding: 4px 8px; font-size: 11px; line-height: 1.2; color: var(--planner-muted, #6b7280); }
.asset-name { height: 26px; padding: 0 8px; line-height: 1.05; }
.asset-weekend { background: var(--planner-subtle, #f9fafb); }
.asset-month-start { border-left: 2px solid #9ca3af; }
.asset-bar, .asset-empty { display: block; width: 100%; max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.asset-bar { border-left: 3px solid transparent; padding: 4px; border-radius: 3px; text-align: left; font-size: 11px; }
.asset-empty { min-height: 25px; color: transparent; }
.asset-empty:hover, .asset-empty:focus-visible { color: var(--planner-text, #374151); background: var(--planner-subtle, #f3f4f6); }
</style>
