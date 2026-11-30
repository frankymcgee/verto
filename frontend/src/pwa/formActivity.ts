import { ref } from 'vue'

export function isFormPath(path: string) {
  return /\/(?:new|edit|voice-jha|jha)\//.test(path)
}

// Route editors and embedded editors both defer app updates and reconnect work.
let routeFormOpen = typeof window !== 'undefined' && isFormPath(window.location.pathname)
const embeddedEditors = new Set<symbol>()
export const formOpen = ref(routeFormOpen)

function updateFormActivity() {
  formOpen.value = routeFormOpen || embeddedEditors.size > 0
}

export function setFormPath(path: string) {
  routeFormOpen = isFormPath(path)
  updateFormActivity()
}

/** Keep an embedded editor safe until it saves, closes, or unmounts. */
export function acquireFormActivity() {
  const editor = Symbol('embedded-editor')
  embeddedEditors.add(editor)
  updateFormActivity()
  return () => {
    embeddedEditors.delete(editor)
    updateFormActivity()
  }
}
