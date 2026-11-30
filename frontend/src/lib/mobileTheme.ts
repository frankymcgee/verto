import { createUserTheme, type ThemePreference } from '../../../shared/userTheme'
import { apiRequest } from './api'

const theme = createUserTheme(
  async () => {
    const { message } = await apiRequest<{ message: { user: string; theme: ThemePreference } }>(
      '/api/method/verto.api.mobile.theme.get_user_theme', { cache: 'no-store' },
    )
    return message
  },
  value => {
    const body = new FormData()
    body.set('theme', value)
    return apiRequest('/api/method/frappe.core.doctype.user.user.switch_theme', { method: 'POST', body })
  },
)

export const installMobileTheme = theme.install
export const useMobileTheme = theme.useTheme
