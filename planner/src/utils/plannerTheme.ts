import { frappeRequest } from 'frappe-ui'
import { createUserTheme } from '../../../shared/userTheme'

const theme = createUserTheme(
  () => frappeRequest({ url: 'verto.api.mobile.theme.get_user_theme', method: 'GET' }),
  value => frappeRequest({
    url: 'frappe.core.doctype.user.user.switch_theme', method: 'POST', params: { theme: value },
  }),
)

export const installPlannerTheme = theme.install
export const usePlannerTheme = theme.useTheme
export { themeChoices } from '../../../shared/userTheme'
