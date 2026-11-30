<script>
const lastScope = { customer: '', site: '', mobilisationDate: '' }
</script>

<script setup>
import { onMounted, ref, watch } from 'vue'
import { Button, Dialog, FormControl, TabList, Tabs, TabTrigger, createResource } from 'frappe-ui'
import { TabsContent } from 'reka-ui'
import Link from './Link.vue'

const props = defineProps({ employee: { type: Object, required: true } })
const emit = defineEmits(['close'])
const tab = ref('overview')
const profile = ref(null)
const records = ref([])
const readiness = ref(null)
const profileError = ref(false)
const checkError = ref(false)
const customer = ref(lastScope.customer)
const site = ref(lastScope.site)
const mobilisationDate = ref(lastScope.mobilisationDate)
function statusColor(status, validity = false) {
  if (['Rejected', 'Expired', 'Missing', 'Evidence missing', 'Expiry missing', 'Not yet valid',
    'Credential unavailable', 'Action required', 'Employee inactive'].includes(status)) {
    return 'bg-surface-red-1 text-ink-red-7'
  }
  if (['Pending Verification', 'Expiring Soon'].includes(status)) return 'bg-surface-amber-1 text-ink-amber-8'
  if (['Verified', 'Ready', 'Valid'].includes(status) && !validity) return 'bg-surface-green-1 text-ink-green-7'
  return 'bg-surface-gray-2 text-ink-gray-6'
}

const fields = {
  name: 'Employee ID', company: 'Company', department: 'Department', designation: 'Designation',
  employment_type: 'Employment type', branch: 'Branch', status: 'Employment status',
  date_of_joining: 'Date joined', company_email: 'Work email', cell_number: 'Mobile', reports_to: 'Reports to',
}
const endpoint = '/api/method/verto.api.mobilisation.get_employee_profile'
const profileRequest = createResource({ url: endpoint, method: 'GET' })
const checkRequest = createResource({ url: endpoint, method: 'GET' })
let revision = 0
watch(customer, () => { site.value = '' }, { flush: 'sync' })
watch([customer, site, mobilisationDate], () => {
  Object.assign(lastScope, { customer: customer.value, site: site.value, mobilisationDate: mobilisationDate.value })
  revision++
  readiness.value = null
  checkError.value = false
}, { flush: 'sync' })

async function loadProfile() {
  profileError.value = false
  try {
    const data = await profileRequest.fetch({ employee: props.employee.name })
    profile.value = data.profile
    records.value = data.records
  } catch {
    profileError.value = true
  }
}

async function checkReadiness() {
  if (!customer.value || checkRequest.loading) return
  const current = ++revision
  checkError.value = false
  readiness.value = null
  try {
    const data = await checkRequest.fetch({
      employee: props.employee.name,
      customer: customer.value,
      ...(site.value ? { site: site.value } : {}),
      ...(mobilisationDate.value ? { mobilisation_date: mobilisationDate.value } : {}),
    })
    if (revision === current) readiness.value = data.readiness
  } catch {
    if (revision === current) checkError.value = true
  }
}
onMounted(loadProfile)
</script>

<template>
  <Dialog :open="true" :title="employee.label" size="xl" :show-close-button="true"
    @update:open="value => { if (!value) emit('close') }">
    <div class="max-h-[calc(100dvh-12rem)] overflow-y-auto px-6 py-5">
      <p v-if="profileRequest.loading" role="status">Loading employee profile…</p>
      <div v-else-if="profileError" class="space-y-3">
        <p role="alert">This employee profile could not be loaded. Check your access or try again.</p>
        <Button @click="loadProfile">Try again</Button>
      </div>
      <Tabs v-else-if="profile" v-model="tab">
        <TabList aria-label="Employee profile sections">
          <TabTrigger value="overview" label="Overview" />
          <TabTrigger value="credentials" label="Credentials" />
          <TabTrigger value="mobilisation" label="Mobilisation" />
        </TabList>
        <TabsContent value="overview" class="mt-4">
          <dl class="grid gap-3 sm:grid-cols-2">
            <div v-for="(label, field) in fields" :key="field">
              <template v-if="profile[field]">
                <dt class="text-sm text-ink-gray-6">{{ label }}</dt>
                <dd class="break-words text-sm-medium">{{ profile[field] }}</dd>
              </template>
            </div>
          </dl>
        </TabsContent>
        <TabsContent value="credentials" class="mt-4">
          <p v-if="!records.length" class="text-sm">No employee credentials are available to view.</p>
          <ul v-else class="max-h-96 divide-y overflow-y-auto">
            <li v-for="record in records" :key="record.name" class="py-2 text-sm">
              <div class="font-medium">{{ record.credential }}</div>
              <div v-if="record.category || record.expiry_date" class="text-ink-gray-6">{{ [record.category, record.expiry_date].filter(Boolean).join(' · ') }}</div>
              <div class="mt-1 flex flex-wrap gap-2">
                <span v-if="record.verification" class="rounded-full px-2 py-1 text-xs-medium" :class="statusColor(record.verification)">{{ record.verification }}</span>
                <span v-if="record.validity" class="rounded-full px-2 py-1 text-xs-medium" :class="statusColor(record.validity, true)">{{ record.validity }}</span>
              </div>
            </li>
          </ul>
        </TabsContent>
        <TabsContent value="mobilisation" class="mt-4 space-y-4">
          <form class="space-y-3" @submit.prevent="checkReadiness">
            <div class="grid gap-3 sm:grid-cols-2">
              <Link v-model="customer" doctype="Customer" label="Customer" />
              <Link v-model="site" doctype="Shift Location" label="Site location" :disabled="!customer" />
            </div>
            <FormControl v-model="mobilisationDate" type="date" label="Required valid through (defaults to today)" />
            <Button type="submit" variant="solid" :disabled="!customer || checkRequest.loading" :loading="checkRequest.loading">
              Check readiness
            </Button>
          </form>
          <p v-if="checkError" role="alert">Readiness could not be checked. Verify your access and the selected details.</p>
          <div v-if="readiness" class="space-y-2" aria-live="polite">
            <p class="flex flex-wrap items-center gap-2 text-sm">
              <span class="rounded-full px-2 py-1 text-xs-semibold" :class="statusColor(readiness.status)">{{ readiness.status }}</span>
              <span class="text-ink-gray-6">{{ readiness.date }}</span>
            </p>
            <ul class="max-h-64 divide-y overflow-y-auto">
              <li v-for="item in readiness.requirements" :key="item.name" class="py-2 text-sm">
                <div class="flex flex-wrap items-center gap-2">
                  <span class="font-medium">{{ item.credential }}</span>
                  <span class="rounded-full px-2 py-1 text-xs-medium" :class="statusColor(item.status)">{{ item.status }}</span>
                </div>
                <div>{{ item.kind }} · {{ item.site || 'Customer-wide' }}<span v-if="item.expiry_date"> · Expires {{ item.expiry_date }}</span></div>
              </li>
            </ul>
          </div>
        </TabsContent>
      </Tabs>
    </div>
  </Dialog>
</template>
