import { flushPromises, mount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import { setConfig } from 'frappe-ui'
import AnnualAssetTable from '../src/components/AnnualAssetTable.vue'

it('uses the annual roster dimensions even with a long allocation label', async () => {
  setConfig('resourceFetcher', vi.fn().mockResolvedValue({
    assets: [{ name: 'UTE-001', asset_name: 'Utility vehicle', status: 'Submitted' }],
    vehicles: [{ name: 'UTE-001', license_plate: '1ABC123', make: 'Toyota', model: 'Hilux' }],
    allocations: [{
      name: 'ALLOC-001', asset: 'UTE-001', allocation_type: 'Booking',
      project: 'PROJ-0001', project_name: 'A long project name that must fit inside two days',
      start_date: '2026-12-01', end_date: '2026-12-02',
    }, {
      name: 'ALLOC-002', asset: 'UTE-001', allocation_type: 'Booking',
      site: 'Workshop', start_date: '2026-12-03', end_date: '2026-12-03',
      notes: 'Collect keys from reception',
    }],
  }))
  const wrapper = mount(AnnualAssetTable, {
    props: {
      company: 'Company', labelWidth: 300, dayWidth: 28,
      days: [1, 2, 3].map(day => ({
        date: `2026-12-0${day}`, day: String(day), weekday: '', isWeekend: false, isToday: false,
      })),
    },
  })
  try {
    await flushPromises()
    const table = wrapper.get('table').element
    expect(table.style.width).toBe('384px')
    expect(table.style.getPropertyValue('--asset-day-width')).toBe('28px')
    const [assetRow, vehicleRow] = wrapper.findAll('tbody tr')
    expect(assetRow.get('td[colspan="2"] .asset-bar').text()).toContain('A long project name')
    expect(vehicleRow.text()).toContain('Toyota Hilux')
    expect(vehicleRow.text()).toContain('1ABC123')
    expect(vehicleRow.find('.asset-bar').exists()).toBe(false)
    const siteBooking = assetRow.findAll('.asset-bar')[1]
    expect(siteBooking.text()).toBe('Workshop')
    await siteBooking.trigger('mouseenter')
    const [key, card] = wrapper.emitted('showHover')[0]
    expect(key).toBe('allocation:ALLOC-002')
    expect(card).toMatchObject({
      type: 'allocation', title: 'Utility vehicle', badge: 'Booking',
      accent: '#3b82f6', note: 'Collect keys from reception',
    })
    expect(card.rows).toContainEqual({ label: 'Site', value: 'Workshop' })
  } finally {
    wrapper.unmount()
  }
})
