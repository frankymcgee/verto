<template>
  <table class="asset-table" :style="{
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
            <strong>Assets</strong>
            <Button v-if="data?.can_create" size="sm" @click="openBooking()">Book asset</Button>
          </div>
          <FormControl v-model="search" type="search" placeholder="Search assets" aria-label="Search assets" class="mt-2" />
          <div class="mt-2 flex flex-wrap gap-2 text-xs">
            <span :class="tones.Booking">Booked</span>
            <span :class="tones.Maintenance">Maintenance</span>
            <span :class="tones.Unavailable">Unavailable</span>
          </div>
        </th>
        <th v-for="month in months" :key="month.key" :colspan="month.days" class="asset-month">
          {{ month.label }}
        </th>
      </tr>
      <tr>
        <th v-for="day in days" :key="day.date" :class="dayClass(day)" class="asset-date" :title="day.date">
          <div>{{ day.weekday }}</div>{{ day.day }}
        </th>
      </tr>
    </thead>
    <tbody>
      <tr v-if="loading || loadError || !rows.length">
        <td class="asset-label px-2 py-2" role="status">
          <span v-if="loading">Loading assets…</span>
          <template v-else-if="loadError">
            Assets could not be loaded.
            <Button size="sm" @click="refresh">Retry</Button>
          </template>
          <span v-else>No matching assets.</span>
        </td>
        <td :colspan="days.length"></td>
      </tr>
      <tr v-for="row in visibleRows" :key="row.asset.name">
        <th class="asset-label asset-name" scope="row">
          <div class="truncate font-medium" :title="row.asset.asset_name">{{ row.asset.asset_name }}</div>
          <div class="truncate text-xs text-ink-gray-6">{{ [row.asset.name, row.asset.asset_category, blocked(row.asset) ? row.asset.status : ''].filter(Boolean).join(' · ') }}</div>
        </th>
        <td v-for="cell in row.cells" :key="cell.day.date" :colspan="cell.span" :class="dayClass(cell.day)">
          <button v-if="cell.allocation" type="button" class="asset-bar"
            :class="tones[cell.allocation.allocation_type]" :title="allocationLabel(cell.allocation)"
            @click="openBooking(cell.allocation)">
            {{ allocationLabel(cell.allocation) }}
          </button>
          <button v-else-if="data?.can_create" type="button" class="asset-empty"
            :aria-label="`Allocate ${row.asset.asset_name} on ${cell.day.date}`"
            @click="openBooking(null, row.asset.name, cell.day.date)">+</button>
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
        <Select label="Asset" v-model="draft.asset" :options="assetOptions" :disabled="!!editing || !editable || saving" />
        <Select label="Type" v-model="draft.allocation_type" :options="typeOptions" :disabled="!editable || saving" />
        <Link v-if="draft.allocation_type === 'Booking'" doctype="Project" label="Project"
          :model-value="draft.project" :filters="{ company }" :disabled="!editable || saving"
          @update:model-value="(project: string) => { if (draft && draft.project !== project) { draft.project = project; draft.task = '' } }" />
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

type Day = { date: string; day: string; weekday: string; isWeekend: boolean; isToday: boolean }
type Asset = { name: string; asset_name: string; asset_category: string; status: string }
type Kind = 'Booking' | 'Maintenance' | 'Unavailable'
type AllocationValues = {
  asset: string; allocation_type: Kind; project: string; task: string; site: string
  start_date: string; end_date: string; notes: string
}
type Allocation = AllocationValues & { name: string; modified: string }
type Dataset = { assets: Asset[]; allocations: Allocation[]; can_create: boolean; can_write: boolean }
type Cell = { day: Day; span: number; allocation?: Allocation }
const props = defineProps<{
  company: string
  labelWidth: number
  dayWidth: number
  days: Day[]
  months: { key: string; days: number; label: string }[]
}>()
const data = ref<Dataset>()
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
const assetOptions = computed(() => (data.value?.assets || []).map(a => ({
  label: `${a.asset_name} · ${a.name}`, value: a.name,
})))
const typeOptions: Kind[] = ['Booking', 'Maintenance', 'Unavailable']
const tones: Record<Kind, string> = {
  Booking: 'bg-surface-blue-1 text-ink-blue-7',
  Maintenance: 'bg-surface-amber-1 text-ink-amber-8',
  Unavailable: 'bg-surface-gray-2 text-ink-gray-7',
}
const blocked = (asset: Asset) => ['Sold', 'Scrapped', 'In Maintenance', 'Out of Order', 'Work In Progress'].includes(asset.status)
const dayClass = (day: Day) => ({ 'asset-weekend': day.isWeekend, 'asset-today': day.isToday })
const allocationLabel = (a: Allocation) => a.allocation_type === 'Booking' ? a.project : a.allocation_type
let revision = 0

async function refresh() {
  const first = props.days[0]?.date
  const last = props.days.at(-1)?.date
  if (!first || !last || !props.company) return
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
  return (data.value?.assets || []).filter(a =>
    [a.name, a.asset_name, a.asset_category].some(value => value?.toLowerCase().includes(query)),
  )
})
const visibleRows = computed(() => {
  const allocations = new Map<string, Allocation[]>()
  for (const allocation of data.value?.allocations || []) {
    const entries = allocations.get(allocation.asset) || []
    entries.push(allocation)
    allocations.set(allocation.asset, entries)
  }
  return rows.value.slice(0, rowLimit.value).map(asset => ({
    asset, cells: toCells(allocations.get(asset.name) || []),
  }))
})
watch(search, () => { rowLimit.value = 40 })

function openBooking(allocation: Allocation | null = null, asset = '', date = '') {
  editing.value = allocation
  const day = date || props.days.find(d => d.isToday)?.date || props.days[0].date
  const selected = data.value?.assets.find(row => row.name === asset)
  draft.value = allocation ? { ...allocation } : {
    asset, start_date: day, end_date: day, allocation_type: selected && blocked(selected) ? 'Unavailable' : 'Booking',
    project: '', task: '', site: '', notes: '',
  }
  saveError.value = ''
  confirmCancel.value = false
}

function close() {
  draft.value = undefined
  editing.value = null
  confirmCancel.value = false
}

async function save(cancel: boolean) {
  if (!draft.value || !editable.value || saving.value) return
  const values = { ...draft.value }
  if (!cancel && (!values.asset || !values.start_date || !values.end_date || (values.allocation_type === 'Booking' && !values.project))) {
    saveError.value = 'Select an asset, dates and a project for bookings.'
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
.asset-table { border-collapse: separate; border-spacing: 0; table-layout: fixed; }
.asset-label-col { width: var(--asset-label-width); }
.asset-day-col { width: var(--asset-day-width); }
.asset-table th, .asset-table td { border-bottom: 1px solid var(--planner-line, #e5e7eb); border-right: 1px solid var(--planner-line, #e5e7eb); }
.asset-label { position: sticky; left: 0; z-index: 3; background: var(--planner-base, white); width: var(--asset-label-width); max-width: var(--asset-label-width); text-align: left; }
.asset-heading { top: 0; z-index: 5; height: 128px; padding: 8px; }
.asset-name { height: 34px; padding: 4px 8px; }
.asset-month, .asset-date { position: sticky; z-index: 4; background: var(--planner-subtle, #f9fafb); height: 64px; }
.asset-month { top: 0; }
.asset-date { top: 64px; font-size: 11px; }
.asset-weekend { background: var(--planner-subtle, #f9fafb); }
.asset-today { box-shadow: inset 2px 0 var(--planner-today-line, #dc6262); }
.asset-bar, .asset-empty { display: block; width: 100%; max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.asset-bar { padding: 4px; border-radius: 3px; text-align: left; font-size: 11px; }
.asset-empty { min-height: 30px; color: transparent; }
.asset-empty:hover, .asset-empty:focus-visible { color: var(--planner-text, #374151); background: var(--planner-subtle, #f3f4f6); }
</style>
