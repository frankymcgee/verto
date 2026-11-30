import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { Dialog, FormControl } from 'frappe-ui'
import MyQualifications from '../src/components/MyQualifications.vue'
import { formOpen, setFormPath } from '../src/pwa/formActivity'

const mocks = vi.hoisted(() => ({ api: vi.fn(), registerGuard: vi.fn(), toast: vi.fn() }))
vi.mock('../src/lib/api', () => ({ apiRequest: mocks.api }))
vi.mock('vue-router', async importOriginal => ({ ...await importOriginal(), onBeforeRouteLeave: mocks.registerGuard }))
vi.mock('frappe-ui', async importOriginal => ({ ...await importOriginal(), toast: { success: mocks.toast } }))
vi.mock('../src/lib/connection', async () => ({ serverReachable: (await import('vue')).ref(true) }))

const endpoint = '/api/method/verto.api.mobile.qualifications.'
const employee = { name: 'EMP-001', employee_name: 'Test User', status: 'Active' }
const option = (extra = {}) => ({ name: 'Working at heights', label: 'Working at heights', qualification_category: 'Competency',
  requires_evidence: 1, has_expiry: 1, default_validity_months: 24, expiry_warning_days: 60, ...extra })
const record = (extra = {}) => ({ name: 'QUAL-1', qualification: 'Working at heights', qualification_category: 'Competency',
  certificate_number: 'ABC-123', issuing_authority: 'Training Provider', issue_date: '2024-12-31', expiry_date: '2026-12-31',
  does_not_expire: 0, evidence: '/private/files/evidence.pdf',
  evidence_url: `${endpoint}download_my_qualification_evidence?row_name=QUAL-1`,
  verification_status: 'Verified', validity_status: 'Expiring Soon', is_current: 1,
  days_until_expiry: 31, expiry_warning_days: 60, ...extra })
const payload = (extra = {}) => ({ employee, records: [record()], options: [option()], can_submit: true,
  max_file_size: 2 * 1024 * 1024, allowed_extensions: ['pdf', 'png', 'jpg', 'jpeg', 'webp'], ...extra })
let wrapper
function field(label) { return wrapper.findAllComponents(FormControl).find(control => control.props('label') === label) }
async function setField(label, value) {
  const control = field(label)
  expect(control, label).toBeTruthy()
  control.vm.$emit('update:modelValue', value)
  await flushPromises()
}
async function click(label) {
  const button = wrapper.findAll('button').find(button => button.text() === label)
  expect(button, label).toBeTruthy()
  await button.trigger('click')
  await flushPromises()
}
async function render(data = payload()) {
  mocks.api.mockResolvedValueOnce({ message: data })
  wrapper = mount(MyQualifications, { attachTo: document.body })
  await flushPromises()
}
async function chooseFile(file = new File(['evidence'], 'certificate.pdf', { type: 'application/pdf' })) {
  const input = wrapper.get('input[type="file"]')
  Object.defineProperty(input.element, 'files', { configurable: true, value: [file] })
  await input.trigger('change')
  return file
}
async function fillSubmission() {
  await click('Add new')
  await setField('Qualification, competency or induction', 'Working at heights')
  await setField('Certificate / licence number', 'NEW-123')
  await setField('Issue date', '2026-11-30')
  await setField('Expiry date', '2028-11-30')
  await chooseFile()
}
beforeEach(() => {
  vi.clearAllMocks()
  setFormPath('/my-profile')
})
afterEach(() => {
  wrapper?.unmount()
  document.body.innerHTML = ''
  vi.restoreAllMocks()
})

describe('My qualifications and competencies', () => {
  it('loads live records with separate verification and expiry status, and safe evidence links', async () => {
    await render(payload({ records: [record(), record({ name: 'QUAL-2', qualification: 'Site induction', does_not_expire: 1,
      expiry_date: '', days_until_expiry: null, verification_status: 'Pending Verification', validity_status: 'Valid',
      evidence_url: 'javascript:alert(1)', notes: '<img src=x onerror=alert(1)>' })] }))
    expect(mocks.api).toHaveBeenCalledWith(`${endpoint}get_my_qualifications`, { cache: 'no-store' })
    expect(wrapper.text()).toContain('Expires in 31 days')
    expect(wrapper.text()).toContain('Pending Verification')
    expect(wrapper.text()).toContain('Does not expire')
    expect(wrapper.findAll('a')).toHaveLength(1)
    expect(wrapper.get('a').attributes('href')).toBe(`${endpoint}download_my_qualification_evidence?row_name=QUAL-1`)
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.findAll('button').some(button => /^Verify|^Approve/.test(button.text()))).toBe(false)
    expect(wrapper.find('input[type="file"]').exists()).toBe(false)
  })

  it('filters renewal, category, pending renewal and historical records without hiding history', async () => {
    await render(payload({ records: [record(), record({ name: 'OLD', is_current: 0, validity_status: 'Superseded' }),
      record({ name: 'RENEWAL', is_current: 0, validity_status: 'Superseded', verification_status: 'Pending Verification', pending_renewal: true }),
      record({ name: 'LICENCE', qualification: 'Driving licence', qualification_category: 'Licence', validity_status: 'Expired', days_until_expiry: -1 })] }))
    expect(wrapper.findAll('[data-qualification]')).toHaveLength(4)
    expect(wrapper.text()).toContain('Expired 1 day ago')
    await setField('Show', 'attention')
    expect(wrapper.findAll('[data-qualification]')).toHaveLength(2)
    await setField('Category', 'Licence')
    expect(wrapper.findAll('[data-qualification]')).toHaveLength(1)
    await setField('Category', '')
    await setField('Show', 'pending')
    expect(wrapper.get('[data-qualification]').attributes('data-qualification')).toBe('RENEWAL')
    expect(wrapper.text()).toContain('Renewal awaiting review')
    await setField('Show', 'history')
    expect(wrapper.get('[data-qualification]').attributes('data-qualification')).toBe('OLD')
    await setField('Search records', 'nothing matches')
    expect(wrapper.text()).toContain('No records match these filters.')
  })

  it('starts renewals with the existing type and issuer but fresh dates, certificate and evidence', async () => {
    await render()
    await wrapper.get('[data-qualification] button').trigger('click')
    await flushPromises()
    expect(wrapper.get('form').text()).toContain('Your existing record stays in place')
    expect(field('Issuing authority').get('input').element.value).toBe('Training Provider')
    expect(field('Certificate / licence number').get('input').element.value).toBe('')
    expect(wrapper.get('input[type="file"]').element.files.length).toBe(0)
    expect(formOpen.value).toBe(true)
    expect(wrapper.get('[data-qualification]').text()).toContain('Verified')
    expect(mocks.api).toHaveBeenCalledTimes(1)
  })

  it('uploads private evidence then submits only allowed fields and blocks repeated taps', async () => {
    await render(payload({ records: [] }))
    await fillSubmission()
    let finishUpload
    mocks.api.mockReturnValueOnce(new Promise(resolve => { finishUpload = resolve }))
    const saved = record({ name: 'NEW', verification_status: 'Pending Verification', validity_status: 'Valid', days_until_expiry: 731 })
    mocks.api.mockResolvedValueOnce({ message: { record: saved, created: true } })
    await wrapper.get('form').trigger('submit')
    await wrapper.get('form').trigger('submit')
    expect(mocks.api).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).toContain('Uploading evidence…')
    const uploadBody = mocks.api.mock.calls[1][1].body
    expect(mocks.api.mock.calls[1][0]).toBe(`${endpoint}upload_qualification_evidence`)
    expect(uploadBody.get('file').name).toBe('certificate.pdf')
    expect(uploadBody.has('doctype')).toBe(false)
    finishUpload({ message: { file_url: '/private/files/certificate.pdf' } })
    await flushPromises()
    const submitBody = mocks.api.mock.calls[2][1].body
    const values = JSON.parse(submitBody.get('data'))
    expect(submitBody.get('request_id')).toBe(uploadBody.get('request_id'))
    expect(values).toEqual({ qualification: 'Working at heights', certificate_number: 'NEW-123', issuing_authority: '',
      issue_date: '2026-11-30', expiry_date: '2028-11-30', does_not_expire: 0, notes: '', evidence: '/private/files/certificate.pdf' })
    expect(wrapper.find('form').exists()).toBe(false)
    expect(formOpen.value).toBe(false)
    expect(wrapper.get('[data-qualification="NEW"]').text()).toContain('Pending Verification')
    expect(wrapper.get('[data-qualification="NEW"]').text()).toContain('Within expiry date')
    expect(mocks.toast).toHaveBeenCalledWith('Submitted for verification')
  })

  it('locks unconfirmed values and replays the identical original payload after a lost save response', async () => {
    await render(payload({ records: [] }))
    await fillSubmission()
    mocks.api.mockResolvedValueOnce({ message: { file_url: '/private/files/certificate.pdf' } })
      .mockRejectedValueOnce(new Error(JSON.stringify([JSON.stringify({ message: 'Connection unavailable.' })])))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('Your entries and selected file are kept here')
    expect(wrapper.get('[role="alert"]').text()).toContain('Connection unavailable.')
    expect(wrapper.get('[role="alert"]').text()).not.toContain('{"message"')
    expect(wrapper.get('form').text()).toContain('certificate.pdf')
    expect(field('Certificate / licence number').get('input').element.value).toBe('NEW-123')
    expect(field('Certificate / licence number').get('input').element.disabled).toBe(true)
    expect(field('Issuing authority').get('input').element.disabled).toBe(true)
    expect(field('Notes (optional)').get('textarea').element.disabled).toBe(true)
    expect(wrapper.get('input[type="file"]').element.disabled).toBe(true)
    expect(wrapper.get('[aria-label="Remove selected evidence"]').element.disabled).toBe(true)
    expect(wrapper.text()).toContain('original details are locked')
    expect(wrapper.findAll('button').some(button => button.text() === 'Retry same submission')).toBe(true)
    // Even a queued file-change event cannot replace evidence for an uncertain save.
    await chooseFile(new File(['replacement'], 'replacement.pdf', { type: 'application/pdf' }))
    expect(wrapper.get('form').text()).toContain('certificate.pdf')
    expect(wrapper.get('form').text()).not.toContain('replacement.pdf')
    expect(formOpen.value).toBe(true)
    const firstAttempt = mocks.api.mock.calls[2][1].body
    mocks.api.mockResolvedValueOnce({ message: { record: record({ name: 'NEW', verification_status: 'Pending Verification' }), created: false } })
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(mocks.api).toHaveBeenCalledTimes(4)
    expect(mocks.api.mock.calls[3][0]).toBe(`${endpoint}submit_qualification`)
    expect(mocks.api.mock.calls[3][1].body.get('request_id')).toBe(firstAttempt.get('request_id'))
    expect(mocks.api.mock.calls[3][1].body.get('data')).toBe(firstAttempt.get('data'))
    expect(wrapper.findAll('[data-qualification]')).toHaveLength(1)
  })

  it.each([403, 417, 422])('allows corrections after a definitive HTTP %s rejection', async status => {
    await render(payload({ records: [] }))
    await fillSubmission()
    mocks.api.mockResolvedValueOnce({ message: { file_url: '/private/files/certificate.pdf' } })
      .mockRejectedValueOnce(Object.assign(new Error('Correct the certificate number.'), { status }))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('You can correct the details')
    expect(field('Certificate / licence number').get('input').element.disabled).toBe(false)
    expect(wrapper.get('input[type="file"]').element.disabled).toBe(false)
    await setField('Certificate / licence number', 'CORRECTED-123')
    mocks.api.mockResolvedValueOnce({ message: { record: record({ name: 'NEW', certificate_number: 'CORRECTED-123', verification_status: 'Pending Verification' }), created: true } })
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(mocks.api).toHaveBeenCalledTimes(4)
    expect(JSON.parse(mocks.api.mock.calls[3][1].body.get('data')).certificate_number).toBe('CORRECTED-123')
    expect(wrapper.get('[data-qualification="NEW"]').text()).toContain('CORRECTED-123')
  })

  it('keeps upload-only failures editable because no qualification submission was sent', async () => {
    await render(payload({ records: [] }))
    await fillSubmission()
    mocks.api.mockRejectedValueOnce(new Error('The upload connection was lost.'))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(mocks.api).toHaveBeenCalledTimes(2)
    expect(mocks.api.mock.calls.some(([url]) => url.endsWith('submit_qualification'))).toBe(false)
    expect(field('Certificate / licence number').get('input').element.disabled).toBe(false)
    expect(wrapper.get('input[type="file"]').element.disabled).toBe(false)
    expect(wrapper.get('[role="alert"]').text()).toContain('You can correct the details')
  })

  it('keeps an earlier unconfirmed payload locked through later rejections and explains leaving truthfully', async () => {
    await render(payload({ records: [] }))
    await fillSubmission()
    mocks.api.mockResolvedValueOnce({ message: { file_url: '/private/files/certificate.pdf' } })
      .mockRejectedValueOnce(new Error('The response was lost.'))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    mocks.api.mockRejectedValueOnce(Object.assign(new Error('Access has changed.'), { status: 403 }))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(field('Certificate / licence number').get('input').element.disabled).toBe(true)
    expect(mocks.api.mock.calls[3][1].body.get('data')).toBe(mocks.api.mock.calls[2][1].body.get('data'))
    const leave = mocks.registerGuard.mock.calls[0][0]()
    await flushPromises()
    expect(wrapper.findComponent(Dialog).props('title')).toBe('Leave without confirming?')
    expect(document.body.textContent).toContain('may already have been received')
    expect(document.body.textContent).toContain('does not cancel or delete a saved submission')
    expect(document.body.textContent).not.toContain('have not been submitted')
    wrapper.findComponent(Dialog).vm.$emit('update:open', false)
    expect(await leave).toBe(false)
  })

  it('validates required evidence, expiry order and site upload limits before writing', async () => {
    await render(payload({ records: [], max_file_size: 6 }))
    await click('Add new')
    await setField('Qualification, competency or induction', 'Working at heights')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.get('[role="alert"]').text()).toContain('supporting evidence')
    await chooseFile(new File(['too large'], 'certificate.pdf', { type: 'application/pdf' }))
    expect(wrapper.get('[role="alert"]').text()).toContain('upload limit')
    await chooseFile(new File(['x'], 'certificate.svg', { type: 'image/svg+xml' }))
    expect(wrapper.get('[role="alert"]').text()).toContain('supported file types')
    await chooseFile(new File(['valid'], 'certificate.pdf', { type: 'application/pdf' }))
    await setField('Issue date', '2026-11-30')
    await setField('Expiry date', '2026-11-29')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.get('[role="alert"]').text()).toContain('cannot be before the issue date')
    expect(mocks.api).toHaveBeenCalledTimes(1)
  })

  it('blocks an already-pending type before uploading evidence and retains the whole draft', async () => {
    await render(payload({ records: [record({ verification_status: 'Pending Verification' })] }))
    await fillSubmission()
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('already has a submission awaiting verification')
    expect(wrapper.get('form').text()).toContain('certificate.pdf')
    expect(field('Certificate / licence number').get('input').element.value).toBe('NEW-123')
    expect(mocks.api).toHaveBeenCalledTimes(1)
    expect(mocks.api.mock.calls.some(([url]) => url.endsWith('upload_qualification_evidence'))).toBe(false)
    expect(formOpen.value).toBe(true)
    expect(mocks.toast).not.toHaveBeenCalled()
  })

  it('keeps offline submissions open instead of claiming they are queued or saved', async () => {
    await render(payload({ records: [] }))
    await fillSubmission()
    vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false)
    await wrapper.get('form').trigger('submit')
    expect(wrapper.get('[role="alert"]').text()).toContain('Reconnect to submit')
    expect(wrapper.get('form').text()).toContain('certificate.pdf')
    expect(mocks.api).toHaveBeenCalledTimes(1)
    expect(mocks.toast).not.toHaveBeenCalled()
  })

  it('supports non-expiring options without requiring an expiry date or optional evidence', async () => {
    await render(payload({ records: [], options: [option({ has_expiry: 0, requires_evidence: 0 })] }))
    await click('Add new')
    await setField('Qualification, competency or induction', 'Working at heights')
    expect(field('Expiry date')).toBeUndefined()
    mocks.api.mockResolvedValueOnce({ message: { record: record({ verification_status: 'Pending Verification', does_not_expire: 1 }), created: true } })
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(mocks.api.mock.calls[1][0]).toBe(`${endpoint}submit_qualification`)
    expect(JSON.parse(mocks.api.mock.calls[1][1].body.get('data')).does_not_expire).toBe(1)
  })

  it('protects navigation and refresh until the draft is explicitly discarded', async () => {
    await render(payload({ records: [] }))
    await fillSubmission()
    const guard = mocks.registerGuard.mock.calls[0][0]
    const leave = guard()
    await flushPromises()
    expect(wrapper.findComponent(Dialog).props('open')).toBe(true)
    wrapper.findComponent(Dialog).vm.$emit('update:open', false)
    expect(await leave).toBe(false)
    expect(wrapper.find('form').exists()).toBe(true)
    expect(formOpen.value).toBe(true)
    const event = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(event)
    expect(event.defaultPrevented).toBe(true)
    const discard = guard()
    await flushPromises()
    const button = [...document.querySelectorAll('button')].find(item => item.textContent.trim() === 'Discard submission')
    expect(button).toBeTruthy()
    button.click()
    expect(await discard).toBe(true)
    expect(formOpen.value).toBe(false)
    expect(mocks.api).toHaveBeenCalledTimes(1)
  })

  it('hides submission for unavailable employee access and clears stale records on refresh failure', async () => {
    await render(payload({ can_submit: false }))
    expect(wrapper.findAll('button').some(button => button.text() === 'Add new')).toBe(false)
    expect(wrapper.text()).toContain('available to view')
    mocks.api.mockRejectedValueOnce(new Error('Current access could not be checked.'))
    await click('Refresh')
    expect(wrapper.find('[data-qualification]').exists()).toBe(false)
    expect(wrapper.get('[role="alert"]').text()).toContain('Current access')
    mocks.api.mockResolvedValueOnce({ message: payload({ employee: null, records: [], can_submit: false }) })
    await click('Try again')
    expect(wrapper.text()).toContain('No employee record is linked')
  })
})
