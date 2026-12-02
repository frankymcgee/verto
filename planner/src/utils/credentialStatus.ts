export function statusColor(status?: string, validity = false) {
  if (['Rejected', 'Expired', 'Missing', 'Evidence missing', 'Expiry missing', 'Not yet valid',
    'Credential unavailable', 'Action required', 'Employee inactive', 'Requirements unmet'].includes(status || '')) {
    return 'bg-surface-red-1 text-ink-red-7'
  }
  if (['Pending Verification', 'Expiring Soon', 'Action pending'].includes(status || '')) return 'bg-surface-amber-1 text-ink-amber-8'
  if (['Verified', 'Ready', 'Valid'].includes(status || '') && !validity) return 'bg-surface-green-1 text-ink-green-7'
  return 'bg-surface-gray-2 text-ink-gray-6'
}
