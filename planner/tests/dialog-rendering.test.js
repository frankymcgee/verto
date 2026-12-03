import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { setConfig } from 'frappe-ui'
import EmployeeProfileDialog from '../src/components/EmployeeProfileDialog.vue'
import Link from '../src/components/Link.vue'
import YearViewTable from '../src/components/YearViewTable.vue'
import MonthViewTable from '../src/components/MonthViewTable.vue'
import PlannerTableSurface from '../src/components/PlannerTableSurface.vue'
import ProjectSpanDialog from '../src/components/ProjectSpanDialog.vue'
import ShiftAssignmentDialog from '../src/components/ShiftAssignmentDialog.vue'
import LeaveApplicationDialog from '../src/components/LeaveApplicationDialog.vue'
import { dayjs } from '../src/utils'
import { usePlannerBootstrap } from '../src/utils/bootstrap'

let wrapper, project, events, gridUpdates, profileCalls, shiftTypes
const employees = [{ name: 'EMP-DIALOG', employee_name: 'Alex' }]
const settle = async () => { await flushPromises(); await nextTick() }

beforeEach(() => {
  gridUpdates = vi.fn()
  profileCalls = vi.fn()
  shiftTypes = [{ name: 'DS' }]
  project = { project: 'PROJ-DIALOG', project_name: 'Test project', customer: 'MSS',
    custom_project_location: 'Mine', start_date: '2026-01-01', end_date: '2026-12-31', assignments: {} }
  events = { 'EMP-DIALOG': [
    { name: 'SHIFT-DIALOG', shift_type: 'DS', status: 'Active', start_date: '2026-01-01', end_date: '2026-01-01', color: 'blue' },
    { leave: 'LEAVE-DIALOG', leave_type: 'Annual Leave', from_date: '2026-01-02', to_date: '2026-01-02', status: 'Approved' },
  ] }
  setConfig('resourceFetcher', async ({ url, params }) => {
    if (url.endsWith('get_employee_profile')) {
      profileCalls(params)
      return {
        profile: { name: params.employee, designation: 'Supervisor' },
        records: [{ name: 'CRED-1', credential: 'First Aid', verification: 'Verified', validity: 'Expiring Soon' }],
        readiness: params.customer ? { status: 'Action required', date: '2026-11-30', requirements: [{ name: 'R1', credential: 'Customer induction', status: 'Pending Verification' }] } : null,
      }
    }
    if (url.endsWith('search_link')) return []
    if (url.endsWith('get_year_events')) return structuredClone({ events, project_rows: [project] })
    if (url.endsWith('get_events')) return structuredClone(events)
    if (url.endsWith('get_project_planner_details')) return structuredClone({ ...project, execution_tasks: [] })
    if (url.endsWith('planner_leave.get_details')) return { name: 'LEAVE-DIALOG', fields: [], values: {}, docstatus: 1, status: 'Approved' }
    if (url.endsWith('get_values')) return { name: params.name, employee_name: 'Alex', company: 'MSS', department: 'Operations' }
    if (url === 'frappe.client.get') return { name: params.name, employee: 'EMP-DIALOG', employee_name: 'Alex',
      start_date: '2026-01-01', end_date: '2026-01-01', shift_type: 'DS', status: 'Active' }
    if (url === 'frappe.client.get_list') return []
    if (url.endsWith('get_bootstrap')) return { references: { shift_type: shiftTypes, shift_location: [], designation: [] }, projects: [] }
    throw new Error(`Unexpected request: ${url}`)
  })
})
afterEach(() => { wrapper?.unmount(); document.body.innerHTML = ''; vi.restoreAllMocks() })

async function open(component = YearViewTable) {
  wrapper = mount(component, { attachTo: document.body,
    props: { firstOfMonth: dayjs('2026-01-01'), employees, employeeFilters: {}, shiftFilters: {}, maxHeightPx: 750 },
    global: { mixins: [{ updated() { if (this.$.type === PlannerTableSurface) gridUpdates() } }] },
  })
  await settle()
  gridUpdates.mockClear()
}

describe('Planner dialog rendering', () => {
  it('keeps the customer label stable when link results change', async () => {
    const calls = vi.fn()
    setConfig('resourceFetcher', async ({ params }) => {
      calls(params.txt)
      return params.txt ? [] : [
        { value: 'MSS', description: 'MSS, Contractor' },
        { value: 'CUST-1', description: 'Customer North' },
      ]
    })
    wrapper = mount(Link, { attachTo: document.body, props: { doctype: 'Customer', modelValue: 'MSS' } })
    await settle()
    const input = wrapper.get('input')
    expect(input.element.value).toBe('MSS')
    await wrapper.setProps({ modelValue: 'CUST-1' })
    await settle()
    expect(input.element.value).toBe('Customer North : CUST-1')

    const combobox = wrapper.findComponent({ name: 'Combobox' })
    combobox.vm.$emit('update:query', 'Another customer')
    await vi.waitFor(() => expect(calls).toHaveBeenCalledWith('Another customer'))
    await settle()
    expect(input.element.value).toBe('Customer North : CUST-1')
  })

  it.each([YearViewTable, MonthViewTable])('opens the employee profile from the roster and checks customer readiness', async (table) => {
    await open(table)
    const employeeCell = wrapper.findAll('td').find(cell => cell.findAll('button').some(button => button.text() === 'Alex'))
    await employeeCell.trigger('click')
    await settle()
    const dialog = wrapper.findComponent(EmployeeProfileDialog)
    expect(dialog.exists()).toBe(true)
    expect(document.querySelector('[role="dialog"]').textContent).toContain('Supervisor')
    const credentialsTab = [...document.querySelectorAll('[role="tab"]')].find(button => button.textContent.trim() === 'Credentials')
    credentialsTab.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, button: 0 }))
    await settle()
    expect(document.querySelector('[role="dialog"] .bg-surface-green-1').textContent).toBe('Verified')
    expect(document.querySelector('[role="dialog"] .bg-surface-amber-1').textContent).toBe('Expiring Soon')
    const tab = document.querySelector('[role="tab"][data-value="mobilisation"]')
      || [...document.querySelectorAll('[role="tab"]')].find(button => button.textContent.trim() === 'Mobilisation')
    tab.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, button: 0 }))
    await settle()
    const customerLink = dialog.findAllComponents(Link).find(link => link.props('doctype') === 'Customer')
    customerLink.vm.$emit('update:modelValue', 'MSS')
    await settle()
    document.querySelector('[role="dialog"] form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
    await settle()
    expect(profileCalls).toHaveBeenLastCalledWith({ employee: 'EMP-DIALOG', customer: 'MSS' })
    expect(document.querySelector('[role="dialog"] .bg-surface-red-1').textContent).toBe('Action required')
    expect(document.querySelector('[role="dialog"] .bg-surface-amber-1').textContent).toBe('Pending Verification')
    customerLink.vm.$emit('update:modelValue', '')
  })

  it.each([
    ['project details', '.year-project-span', ProjectSpanDialog],
    ['new shift', '.year-employee-row .year-cell:nth-child(4)', ShiftAssignmentDialog],
    ['existing shift', '.year-employee-row .year-cell:nth-child(2)', ShiftAssignmentDialog],
    ['existing leave', '.year-employee-row .year-cell:nth-child(3)', LeaveApplicationDialog],
  ])('opens and closes %s without rebuilding the annual tables', async (_label, selector, component) => {
    await open()
    const scrollers = wrapper.findAll('.year-roster-scroller').map(node => node.element)
    scrollers[0].scrollLeft = 840
    scrollers[0].dispatchEvent(new Event('scroll'))
    const employeeCell = wrapper.find('.year-employee-name-cell').element
    await wrapper.find(selector).trigger('click'); await settle()
    const dialog = wrapper.findComponent(component)
    expect(dialog.props('modelValue')).toBe(true)
    expect(document.querySelector('[role="dialog"]')).not.toBeNull()
    expect(wrapper.find('.year-employee-name-cell').element).toBe(employeeCell)
    expect(gridUpdates).not.toHaveBeenCalled()
    dialog.vm.$emit('update:modelValue', false)
    await settle()
    expect(dialog.props('modelValue')).toBe(false)
    expect(gridUpdates).not.toHaveBeenCalled()
    expect(scrollers.map(scroller => scroller.scrollLeft)).toEqual([840, 840])
  })

  it('only offers active shift types while retaining the inactive type on an existing assignment', async () => {
    shiftTypes = [
      { name: 'DS', custom_planner_active: 0 },
      { name: 'NS', custom_planner_active: 1 },
      { name: 'OLD', custom_planner_active: 0 },
    ]
    await usePlannerBootstrap().fetch()
    events['EMP-DIALOG'][0].name = 'SHIFT-INACTIVE-TYPE'
    await open()
    await wrapper.find('.year-employee-row .year-cell:nth-child(2)').trigger('click')
    await settle()
    const shiftType = wrapper.findComponent(ShiftAssignmentDialog).findAllComponents({ name: 'Select' })
      .find(select => select.props('label') === 'Shift Type')
    expect(shiftType.props('modelValue')).toBe('DS')
    expect(shiftType.props('options')).toEqual([
      { label: 'Select Shift Type', value: '', disabled: false },
      { label: 'DS (inactive)', value: 'DS', disabled: true },
      { label: 'NS', value: 'NS', disabled: false },
    ])
  })

  it('still renders employee and roster data changes while a dialog is open', async () => {
    await open()
    await wrapper.find('.year-project-span').trigger('click'); await settle()
    await wrapper.setProps({ employees: [{ ...employees[0], employee_name: 'Alex Updated' }] })
    expect(wrapper.find('.year-employee-name-cell').text()).toContain('Alex Updated')
    events['EMP-DIALOG'][0].shift_type = 'NS'
    await wrapper.vm.events.fetch(); await settle()
    expect(wrapper.find('.year-employee-row .year-cell').attributes('aria-label')).toContain('NS')
    expect(gridUpdates).toHaveBeenCalled()
    expect(wrapper.findComponent(ProjectSpanDialog).props('modelValue')).toBe(true)
  })

  it('keeps the monthly grid stable when opening and closing its leave dialog', async () => {
    await open(MonthViewTable)
    await wrapper.find('button.blocked-cell').trigger('click'); await settle()
    const dialog = wrapper.findComponent(LeaveApplicationDialog)
    expect(dialog.props('modelValue')).toBe(true)
    expect(gridUpdates).not.toHaveBeenCalled()
    dialog.vm.$emit('update:modelValue', false); await settle()
    expect(gridUpdates).not.toHaveBeenCalled()
  })
})
