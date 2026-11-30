<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { Button, Dialog, FormControl, toast } from 'frappe-ui'
import { DialogDescription } from 'reka-ui'
import { apiRequest } from '../lib/api'
import { serverReachable } from '../lib/connection'
import { acquireFormActivity } from '../pwa/formActivity'

type Qualification = {
  name: string; qualification: string; qualification_category?: string; induction?: string
  certificate_number?: string; issuing_authority?: string; issue_date?: string; expiry_date?: string
  does_not_expire: boolean | number; evidence?: string; evidence_url?: string
  verification_status: string; validity_status: string; verified_by?: string; verified_on?: string
  is_current: boolean | number; notes?: string; days_until_expiry?: number | null
  expiry_warning_days?: number; pending_renewal?: boolean; renewal_of?: string
}
type QualificationOption = {
  name: string; label: string; qualification_category?: string; induction?: string
  requires_evidence: boolean | number; has_expiry: boolean | number
  default_validity_months: number; expiry_warning_days: number
}
type QualificationsData = {
  employee: { name: string; employee_name?: string; status?: string } | null
  records: Qualification[]; options: QualificationOption[]; can_submit: boolean
  max_file_size: number; allowed_extensions: string[]
}
const endpoint = '/api/method/verto.api.mobile.qualifications.'
const data = ref<QualificationsData | null>(null)
const loading = ref(true)
const loadError = ref('')
const filter = ref('all')
const category = ref('')
const credentialType = ref('')
const search = ref('')
const editing = ref(false)
const saving = ref(false)
// A lost acknowledgement must replay exactly the original values. An edited
// payload under the same request ID would otherwise appear saved but be ignored.
const unconfirmedPayload = ref<string | null>(null)
const fieldsLocked = computed(() => saving.value || Boolean(unconfirmedPayload.value))
const saveStage = ref('')
const formError = ref('')
const success = ref('')
const editor = ref<HTMLElement | null>(null)
const evidenceFile = shallowRef<File | null>(null)
const uploadedEvidence = ref('')
const discardOpen = ref(false)
let resolveDiscard: ((value: boolean) => void) | null = null
let releaseFormActivity: (() => void) | undefined
let requestId = ''
let alive = true
let generation = 0
const form = reactive({ qualification: '', certificate_number: '', issuing_authority: '', issue_date: '', expiry_date: '', does_not_expire: false, notes: '' })
const selectedOption = computed(() => data.value?.options.find(item => item.name === form.qualification))
const selectedCurrent = computed(() => data.value?.records.find(item => item.qualification === form.qualification && item.is_current))
const pendingTypes = computed(() => new Set((data.value?.records || [])
  .filter(item => item.verification_status === 'Pending Verification').map(item => item.qualification)))
const options = computed(() => (data.value?.options || []).map(item => ({
  value: item.name, label: item.induction ? `${item.label} — ${item.induction}` : item.label || item.name,
  description: pendingTypes.value.has(item.name) ? 'Already awaiting verification' : item.qualification_category || 'Other',
  disabled: pendingTypes.value.has(item.name),
})))
const categories = computed(() => [{ label: 'All categories', value: '' },
  ...Array.from(new Set((data.value?.records || []).map(item => item.qualification_category || 'Other')))
    .sort().map(value => ({ label: value, value })),
])
const filters = [
  { value: 'all', label: 'All records' }, { value: 'attention', label: 'Due for renewal' },
  { value: 'pending', label: 'Pending verification' }, { value: 'history', label: 'History' },
]
const pending = (row: Qualification) => row.verification_status === 'Pending Verification'
const history = (row: Qualification) => !row.is_current && !row.pending_renewal
const needsRenewal = (row: Qualification) => Boolean(row.is_current) && ['Expired', 'Expiring Soon'].includes(row.validity_status)
const totals = computed(() => ({
  expired: (data.value?.records || []).filter(row => row.is_current && row.validity_status === 'Expired').length,
  expiring: (data.value?.records || []).filter(row => row.is_current && row.validity_status === 'Expiring Soon').length,
  pending: (data.value?.records || []).filter(pending).length,
}))
const records = computed(() => (data.value?.records || []).filter(row => {
  if (credentialType.value && Boolean(row.induction) !== (credentialType.value === 'induction')) return false
  if (category.value && (row.qualification_category || 'Other') !== category.value) return false
  if (filter.value === 'attention' && !needsRenewal(row)) return false
  if (filter.value === 'pending' && !pending(row)) return false
  if (filter.value === 'history' && !history(row)) return false
  return !search.value.trim() || [row.qualification, row.qualification_category, row.certificate_number, row.issuing_authority, row.induction]
    .join(' ').toLocaleLowerCase().includes(search.value.trim().toLocaleLowerCase())
}).sort((a, b) => {
  const rank = (row: Qualification) => history(row) ? 4 : row.validity_status === 'Expired' ? 0 : needsRenewal(row) ? 1 : pending(row) ? 2 : 3
  return rank(a) - rank(b) || a.qualification.localeCompare(b.qualification) || (b.issue_date || '').localeCompare(a.issue_date || '')
}))
const allowedExtensions = computed(() => (data.value?.allowed_extensions || ['pdf', 'png', 'jpg', 'jpeg', 'webp']).map(value => value.toLowerCase().replace(/^\./, '')))
const acceptedFiles = computed(() => allowedExtensions.value.map(value => `.${value}`).join(','))
const hasDraft = computed(() => editing.value && (Boolean(evidenceFile.value) || Object.values(form).some(Boolean)))

function errorMessage(error: unknown, fallback: string) {
  // Frappe can encode _server_messages as an array of encoded message objects.
  // Keep the resolved message as text; it must never become inline HTML.
  function unpack(value: unknown, depth = 0): string {
    if (depth > 4 || value == null) return ''
    if (Array.isArray(value)) return value.map(item => unpack(item, depth + 1)).filter(Boolean).join('\n')
    if (typeof value === 'object') return unpack((value as { message?: unknown }).message, depth + 1)
    if (typeof value !== 'string') return ''
    try { return unpack(JSON.parse(value), depth + 1) || value } catch { return value }
  }
  return unpack(error instanceof Error ? error.message : error) || fallback
}
function formatDate(value?: string) {
  if (!value) return 'Not supplied'
  const date = new Date(`${value.slice(0, 10)}T00:00:00`)
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short', year: 'numeric' }).format(date)
}
function expiryLabel(row: Qualification) {
  if (row.does_not_expire) return 'Does not expire'
  if (!row.expiry_date) return 'Expiry date not supplied'
  const days = row.days_until_expiry
  if (days === 0) return 'Expires today'
  if (days != null && days < 0) return `Expired ${Math.abs(days)} day${days === -1 ? '' : 's'} ago`
  if (days != null) return `Expires in ${days} day${days === 1 ? '' : 's'}`
  return `Expires ${formatDate(row.expiry_date)}`
}
function validityLabel(row: Qualification) {
  if (row.pending_renewal) return 'Renewal awaiting review'
  if (history(row)) return 'Historical record'
  // A date being in range must never imply that an unverified submission is approved.
  if (row.validity_status === 'Valid') return row.does_not_expire ? 'Does not expire' : 'Within expiry date'
  return row.validity_status || 'Expiry not recorded'
}
function verificationClass(row: Qualification) {
  return row.verification_status === 'Verified' ? 'bg-surface-green-1 text-ink-green-7'
    : row.verification_status === 'Rejected' ? 'bg-surface-red-1 text-ink-red-7' : 'bg-surface-amber-1 text-ink-amber-8'
}
function validityClass(row: Qualification) {
  return !history(row) && row.validity_status === 'Expired' ? 'bg-surface-red-1 text-ink-red-7'
    : !history(row) && row.validity_status === 'Expiring Soon' ? 'bg-surface-amber-1 text-ink-amber-8' : 'bg-surface-gray-2 text-ink-gray-6'
}
function evidenceHref(row: Qualification) {
  // Never render arbitrary attachment URLs as links. The endpoint checks row ownership.
  return row.evidence_url?.startsWith(`${endpoint}download_my_qualification_evidence?`)
    ? row.evidence_url : ''
}
function canRenew(row: Qualification) {
  return data.value?.can_submit && Boolean(row.is_current) && !pending(row)
    && data.value.options.some(item => item.name === row.qualification)
    && !data.value.records.some(item => item.qualification === row.qualification && item.pending_renewal)
}
async function load() {
  const current = ++generation
  loading.value = true
  loadError.value = ''
  try {
    const response = await apiRequest<{ message: QualificationsData }>(`${endpoint}get_my_qualifications`, { cache: 'no-store' })
    if (alive && current === generation) data.value = response.message
  } catch (error) {
    if (alive && current === generation) {
      data.value = null
      loadError.value = errorMessage(error, 'Could not load your qualifications and competencies.')
    }
  } finally {
    if (alive && current === generation) loading.value = false
  }
}
async function start(row?: Qualification) {
  if (editing.value || !data.value?.can_submit) return
  Object.assign(form, { qualification: row?.qualification || '', certificate_number: '', issuing_authority: row?.issuing_authority || '', issue_date: '', expiry_date: '', does_not_expire: false, notes: '' })
  evidenceFile.value = null
  uploadedEvidence.value = ''
  unconfirmedPayload.value = null
  formError.value = success.value = ''
  requestId = crypto.randomUUID()
  editing.value = true
  releaseFormActivity = acquireFormActivity()
  await nextTick()
  editor.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  editor.value?.focus({ preventScroll: true })
}
function closeEditor() {
  editing.value = false
  evidenceFile.value = null
  uploadedEvidence.value = ''
  unconfirmedPayload.value = null
  releaseFormActivity?.()
  releaseFormActivity = undefined
}
function finishDiscard(discard: boolean) {
  const resolve = resolveDiscard
  resolveDiscard = null
  discardOpen.value = false
  resolve?.(discard)
}
function confirmDiscard(): Promise<boolean> {
  if (saving.value) {
    formError.value = 'Please wait for your submission to finish.'
    return Promise.resolve(false)
  }
  if (!hasDraft.value) return Promise.resolve(true)
  if (resolveDiscard) return Promise.resolve(false)
  discardOpen.value = true
  return new Promise(resolve => { resolveDiscard = resolve })
}
async function cancel() {
  const needsRefresh = Boolean(unconfirmedPayload.value)
  if (await confirmDiscard()) {
    closeEditor()
    // A previously received request may now appear in the employee's records.
    if (needsRefresh) await load()
  }
}
function selectFile(event: Event) {
  if (fieldsLocked.value) return
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  formError.value = ''
  if (!allowedExtensions.value.includes(file.name.split('.').pop()?.toLowerCase() || '')) {
    formError.value = `Choose one of the supported file types: ${allowedExtensions.value.join(', ')}.`
    return
  }
  if (!file.size) { formError.value = 'The selected file is empty. Choose another file.'; return }
  if (data.value?.max_file_size && file.size > data.value.max_file_size) {
    formError.value = `The selected file exceeds the ${formatFileSize(data.value.max_file_size)} upload limit.`
    return
  }
  evidenceFile.value = file
  uploadedEvidence.value = ''
}
function removeFile() {
  if (!fieldsLocked.value) { evidenceFile.value = null; uploadedEvidence.value = ''; formError.value = '' }
}
function formatFileSize(size: number) {
  return size >= 1024 * 1024 ? `${(size / (1024 * 1024)).toFixed(1)} MB` : `${Math.ceil(size / 1024)} KB`
}
function validate() {
  if (!selectedOption.value) return 'Choose a qualification or competency from the list.'
  if (pendingTypes.value.has(form.qualification)) return 'This qualification or competency already has a submission awaiting verification. Your entries and selected file are kept here; choose another type or wait for the current submission to be reviewed.'
  if (selectedOption.value.requires_evidence && !evidenceFile.value) return 'Add your certificate or other supporting evidence.'
  if (selectedOption.value.has_expiry && !form.does_not_expire && !form.expiry_date) return 'Enter the expiry date, or confirm that this record does not expire.'
  if (form.issue_date && form.expiry_date && !form.does_not_expire && form.expiry_date < form.issue_date) return 'The expiry date cannot be before the issue date.'
  return ''
}
async function submit() {
  if (saving.value || !editing.value || !data.value?.can_submit) return
  const retryingUnconfirmed = Boolean(unconfirmedPayload.value)
  formError.value = retryingUnconfirmed ? '' : validate()
  if (formError.value) return
  if (!navigator.onLine) {
    formError.value = retryingUnconfirmed
      ? 'Reconnect to confirm your submission. Retry will send the same original details.'
      : 'Reconnect to submit your qualification. Your entries and selected file are kept here while this page stays open.'
    return
  }
  saving.value = true
  const snapshot = { ...form }
  const file = evidenceFile.value
  let sentPayload: string | null = null
  try {
    if (!retryingUnconfirmed && file && !uploadedEvidence.value) {
      saveStage.value = 'Uploading evidence…'
      const body = new FormData()
      body.append('file', file, file.name)
      body.append('request_id', requestId)
      const upload = await apiRequest<{ message: { file_url: string } }>(`${endpoint}upload_qualification_evidence`, { method: 'POST', body, cache: 'no-store' })
      if (!alive) return
      uploadedEvidence.value = upload.message.file_url
    }
    saveStage.value = retryingUnconfirmed ? 'Confirming your original submission…' : 'Submitting for verification…'
    const body = new FormData()
    body.append('request_id', requestId)
    sentPayload = unconfirmedPayload.value || JSON.stringify({ ...snapshot, does_not_expire: snapshot.does_not_expire ? 1 : 0,
      expiry_date: snapshot.does_not_expire ? '' : snapshot.expiry_date, evidence: uploadedEvidence.value })
    body.append('data', sentPayload)
    const response = await apiRequest<{ message: { record: Qualification; created: boolean } }>(`${endpoint}submit_qualification`, { method: 'POST', body, cache: 'no-store' })
    if (!alive) return
    const record = response.message.record
    data.value.records = [record, ...data.value.records.filter(item => item.name !== record.name)]
    filter.value = 'all'; category.value = ''; search.value = ''
    closeEditor()
    success.value = `${record.qualification} submitted for verification. An authorised reviewer will check your record.`
    toast.success('Submitted for verification')
  } catch (error) {
    if (alive) {
      const status = Number((error as { status?: number })?.status || 0)
      const rejected = status >= 400 && status < 500 && ![408, 425, 429].includes(status)
      // A later rejection cannot prove that an earlier, unconfirmed attempt
      // was not received. Only a successful replay can release that snapshot.
      if (sentPayload && (retryingUnconfirmed || !rejected)) unconfirmedPayload.value = sentPayload
      formError.value = `${errorMessage(error, 'Could not submit your record.')} Your entries and selected file are kept here. ${unconfirmedPayload.value
        ? 'We could not confirm whether the save completed. Retry the same submission to confirm it; the original details are locked.'
        : 'You can correct the details and try again.'}`
    }
  } finally {
    if (alive) { saving.value = false; saveStage.value = '' }
  }
}
watch(() => form.qualification, () => {
  if (selectedOption.value && !selectedOption.value.has_expiry) {
    form.does_not_expire = true
    form.expiry_date = ''
  } else {
    form.does_not_expire = false
  }
})
watch(discardOpen, value => { if (!value) finishDiscard(false) }, { flush: 'sync' })
function beforeUnload(event: BeforeUnloadEvent) {
  if (hasDraft.value || saving.value) { event.preventDefault(); event.returnValue = '' }
}
onBeforeRouteLeave(async () => {
  const confirmed = await confirmDiscard()
  if (confirmed) closeEditor()
  return confirmed
})
onMounted(() => { void load(); window.addEventListener('beforeunload', beforeUnload) })
onBeforeUnmount(() => {
  alive = false; ++generation
  releaseFormActivity?.()
  finishDiscard(false)
  window.removeEventListener('beforeunload', beforeUnload)
})
</script>

<template>
  <section class="space-y-4" aria-label="Qualifications, competencies and inductions" :aria-busy="loading || saving">
    <div class="flex flex-wrap items-start justify-between gap-3">
      <div class="min-w-0 flex-1 basis-52">
        <h2 class="text-lg-semibold text-ink-gray-9">Qualifications, competencies &amp; inductions</h2>
        <p class="mt-1 text-sm text-ink-gray-6">View your records and renewal dates. New records require verification by authorised staff.</p>
      </div>
      <div class="flex flex-wrap gap-2">
        <Button variant="subtle" :disabled="loading || editing" @click="load">Refresh</Button>
        <Button v-if="data?.can_submit && data.options.length" variant="solid" :disabled="editing || loading" @click="start()">Add new</Button>
      </div>
    </div>
    <p v-if="loading" role="status" class="py-6 text-sm text-ink-gray-6">Loading your credentials…</p>
    <div v-else-if="loadError" class="space-y-3 rounded-7 border border-outline-gray-1 bg-surface-base p-4">
      <p role="alert" class="text-sm text-ink-red-7">{{ loadError }}</p>
      <Button variant="subtle" @click="load">Try again</Button>
    </div>
    <template v-else-if="data">
      <p v-if="!data.employee" class="text-sm text-ink-gray-6">No employee record is linked to your account.</p>
      <template v-else>
        <p v-if="!data.can_submit" class="rounded-7 bg-surface-gray-1 p-3 text-sm text-ink-gray-6">Your records are available to view. Contact your administrator to submit an update.</p>
        <p v-else-if="!data.options.length" class="rounded-7 bg-surface-gray-1 p-3 text-sm text-ink-gray-6">No credentials are available to select. Ask your administrator to add the required type.</p>
        <p v-if="!serverReachable" role="status" class="text-sm text-ink-amber-8">A connection is needed to submit. Keep this page open to retain your entries and selected file.</p>
        <p v-if="success" role="status" class="rounded-7 bg-surface-green-1 p-3 text-sm text-ink-green-7">{{ success }}</p>

        <form v-if="editing" ref="editor" tabindex="-1" class="space-y-4 rounded-7 border border-outline-gray-2 bg-surface-base p-4 outline-none" @submit.prevent="submit">
          <div class="flex items-start justify-between gap-3">
            <div>
              <h3 class="text-base-semibold text-ink-gray-9">{{ selectedCurrent ? 'Submit a renewal' : 'Add a credential' }}</h3>
              <p class="mt-1 text-sm text-ink-gray-6">Your submission will be marked Pending Verification.</p>
            </div>
            <Button type="button" variant="ghost" :disabled="saving" @click="cancel">{{ unconfirmedPayload ? 'Close' : 'Cancel' }}</Button>
          </div>
          <p v-if="unconfirmedPayload" role="status" class="rounded-7 bg-surface-amber-1 p-3 text-sm text-ink-amber-8">This record may already have been received. Its original details are locked until you retry the same submission and confirm the result.</p>
          <FormControl v-model="form.qualification" type="combobox" label="Qualification, competency or induction" :options="options" placeholder="Search available types" :disabled="fieldsLocked" required />
          <p v-if="selectedOption" class="text-xs text-ink-gray-6">{{ selectedOption.induction || selectedOption.qualification_category || 'Other' }}</p>
          <p v-if="selectedCurrent" class="rounded-7 bg-surface-gray-1 p-3 text-sm text-ink-gray-7">Your existing record stays in place while this renewal is reviewed. Add the new dates and supporting evidence.</p>
          <div class="grid gap-4 sm:grid-cols-2">
            <FormControl v-model="form.certificate_number" label="Certificate / licence number" :disabled="fieldsLocked" :maxlength="140" />
            <FormControl v-model="form.issuing_authority" label="Issuing authority" :disabled="fieldsLocked" :maxlength="140" />
            <FormControl v-model="form.issue_date" type="date" label="Issue date" :disabled="fieldsLocked" :typeable="false" />
            <FormControl v-if="selectedOption?.has_expiry && !form.does_not_expire" v-model="form.expiry_date" type="date" label="Expiry date" :disabled="fieldsLocked" :typeable="false" required />
          </div>
          <FormControl v-if="selectedOption?.has_expiry" v-model="form.does_not_expire" type="checkbox" label="This record does not expire" :disabled="fieldsLocked" />
          <p v-else-if="selectedOption" class="text-sm text-ink-gray-6">This credential does not expire.</p>
          <div class="space-y-2">
            <label for="qualification-evidence" class="block text-sm-medium text-ink-gray-7">Supporting evidence {{ selectedOption?.requires_evidence ? '(required)' : '(optional)' }}</label>
            <input id="qualification-evidence" type="file" :accept="acceptedFiles" :disabled="fieldsLocked" aria-describedby="qualification-evidence-help" class="block w-full min-w-0 rounded border border-outline-gray-2 bg-surface-base px-3 py-2 text-sm text-ink-gray-7" @change="selectFile" />
            <p id="qualification-evidence-help" class="text-xs text-ink-gray-6">{{ allowedExtensions.map(value => value.toUpperCase()).join(', ') }}<span v-if="data.max_file_size"> · Maximum {{ formatFileSize(data.max_file_size) }}</span>. Your evidence is uploaded privately when you submit.</p>
            <div v-if="evidenceFile" class="flex items-center justify-between gap-3 rounded-7 bg-surface-gray-1 p-3">
              <p class="min-w-0 break-words text-sm text-ink-gray-8">{{ evidenceFile.name }} · {{ formatFileSize(evidenceFile.size) }}</p>
              <Button type="button" variant="ghost" :disabled="fieldsLocked" aria-label="Remove selected evidence" @click="removeFile">Remove</Button>
            </div>
          </div>
          <FormControl v-model="form.notes" type="textarea" label="Notes (optional)" :disabled="fieldsLocked" :maxlength="2000" :rows="3" />
          <p v-if="formError" role="alert" class="whitespace-pre-wrap break-words text-sm text-ink-red-7">{{ formError }}</p>
          <p v-if="saving" role="status" class="text-sm text-ink-gray-6">{{ saveStage }}</p>
          <div class="flex flex-wrap justify-end gap-2">
            <Button type="button" variant="subtle" :disabled="saving" @click="cancel">{{ unconfirmedPayload ? 'Close submission' : 'Cancel submission' }}</Button>
            <Button type="submit" variant="solid" :loading="saving" :disabled="saving">{{ unconfirmedPayload ? 'Retry same submission' : 'Submit for verification' }}</Button>
          </div>
        </form>

        <div v-if="data.records.length" class="grid grid-cols-3 gap-2" aria-label="Renewal summary">
          <div class="rounded-7 border border-outline-gray-1 bg-surface-base p-3"><p class="text-lg-semibold text-ink-red-7">{{ totals.expired }}</p><p class="text-xs text-ink-gray-6">Expired</p></div>
          <div class="rounded-7 border border-outline-gray-1 bg-surface-base p-3"><p class="text-lg-semibold text-ink-amber-8">{{ totals.expiring }}</p><p class="text-xs text-ink-gray-6">Expiring soon</p></div>
          <div class="rounded-7 border border-outline-gray-1 bg-surface-base p-3"><p class="text-lg-semibold text-ink-gray-9">{{ totals.pending }}</p><p class="text-xs text-ink-gray-6">Pending verification</p></div>
        </div>
        <div v-if="data.records.length" class="grid gap-3 sm:grid-cols-3">
          <FormControl v-model="search" label="Search records" placeholder="Name or certificate number" />
          <FormControl v-model="category" type="select" label="Category" :options="categories" />
          <FormControl v-model="filter" type="select" label="Show" :options="filters" />
        </div>
        <FormControl v-if="data.records.some(row => row.induction)" v-model="credentialType" type="select" label="Credential type" :options="[{ label: 'All credentials', value: '' }, { label: 'Inductions', value: 'induction' }, { label: 'Qualifications and competencies', value: 'qualification' }]" />
        <p v-if="!data.records.length" class="rounded-7 border border-outline-gray-1 bg-surface-base p-5 text-sm text-ink-gray-6">No credentials have been added to your profile yet.</p>
        <p v-else-if="!records.length" class="py-5 text-sm text-ink-gray-6">No records match these filters.</p>
        <ul v-else class="space-y-3" aria-label="Qualification records">
          <li v-for="row in records" :key="row.name" class="space-y-3 rounded-7 border border-outline-gray-1 bg-surface-base p-4" :data-qualification="row.name">
            <div>
              <h3 class="break-words text-base-semibold text-ink-gray-9">{{ row.qualification }}</h3>
              <p class="mt-1 text-xs text-ink-gray-6">{{ row.induction || row.qualification_category || 'Other' }}</p>
            </div>
            <div class="flex flex-wrap gap-2 text-xs-medium">
              <span class="rounded-full px-2 py-1" :class="verificationClass(row)">{{ row.verification_status || 'Pending Verification' }}</span>
              <span class="rounded-full px-2 py-1" :class="validityClass(row)">{{ validityLabel(row) }}</span>
            </div>
            <p class="text-sm-medium" :class="needsRenewal(row) ? 'text-ink-red-7' : 'text-ink-gray-7'">{{ expiryLabel(row) }}</p>
            <dl class="grid gap-x-5 gap-y-2 text-sm sm:grid-cols-2">
              <div v-if="row.certificate_number"><dt class="text-xs text-ink-gray-6">Certificate / licence number</dt><dd class="break-words text-ink-gray-9">{{ row.certificate_number }}</dd></div>
              <div v-if="row.issuing_authority"><dt class="text-xs text-ink-gray-6">Issuing authority</dt><dd class="break-words text-ink-gray-9">{{ row.issuing_authority }}</dd></div>
              <div v-if="row.issue_date"><dt class="text-xs text-ink-gray-6">Issue date</dt><dd class="text-ink-gray-9">{{ formatDate(row.issue_date) }}</dd></div>
              <div v-if="row.expiry_date && !row.does_not_expire"><dt class="text-xs text-ink-gray-6">Expiry date</dt><dd class="text-ink-gray-9">{{ formatDate(row.expiry_date) }}</dd></div>
            </dl>
            <p v-if="row.notes" class="whitespace-pre-wrap break-words text-sm text-ink-gray-6">{{ row.notes }}</p>
            <p v-if="row.pending_renewal" class="text-xs text-ink-gray-6">Your existing record remains current until an authorised reviewer verifies this renewal.</p>
            <div v-if="evidenceHref(row) || canRenew(row)" class="flex flex-wrap items-center gap-3">
              <a v-if="evidenceHref(row)" :href="evidenceHref(row)" target="_blank" rel="noopener noreferrer" class="text-sm-medium text-ink-gray-9 underline underline-offset-4">View evidence<span class="sr-only"> for {{ row.qualification }}</span></a>
              <Button v-if="canRenew(row)" type="button" variant="subtle" :disabled="editing" @click="start(row)">Add renewal<span class="sr-only"> for {{ row.qualification }}</span></Button>
            </div>
          </li>
        </ul>
      </template>
    </template>
    <Dialog v-model:open="discardOpen" :title="unconfirmedPayload ? 'Leave without confirming?' : 'Discard this submission?'" size="sm" :show-close-button="true">
      <DialogDescription v-if="unconfirmedPayload" class="text-sm text-ink-gray-6">Your record may already have been received. Leaving closes this form; it does not cancel or delete a saved submission. Return to retry and confirm the original record, or leave and refresh your records before submitting again.</DialogDescription>
      <DialogDescription v-else class="text-sm text-ink-gray-6">Your entries and selected file have not been submitted. Keep editing to finish this record, or discard them to leave.</DialogDescription>
      <template #actions>
        <div class="flex flex-wrap justify-end gap-2">
          <Button variant="subtle" @click="finishDiscard(false)">{{ unconfirmedPayload ? 'Return to submission' : 'Keep editing' }}</Button>
          <Button variant="solid" @click="finishDiscard(true)">{{ unconfirmedPayload ? 'Leave without confirming' : 'Discard submission' }}</Button>
        </div>
      </template>
    </Dialog>
  </section>
</template>
