import { ref, watch } from 'vue'
export const routeParams = ref(new URLSearchParams(location.hash.split('?')[1] || ''))
window.addEventListener('hashchange', () => {
  routeParams.value = new URLSearchParams(location.hash.split('?')[1] || '')
})
export function setRouteParam(key: string, value: string) {
  const params = new URLSearchParams(location.hash.split('?')[1] || '')
  if (value) params.set(key, value)
  else params.delete(key)
  const hash = location.hash.split('?')[0] + (params.size ? '?' + params.toString() : '')
  if (location.hash !== hash) location.hash = hash
}

export function replaceRouteParams(values: Record<string, string>) {
  const params = new URLSearchParams(location.hash.split('?')[1] || '')
  for (const [key, value] of Object.entries(values)) {
    if (value) params.set(key, value)
    else params.delete(key)
  }
  const hash = location.hash.split('?')[0] + (params.size ? '?' + params.toString() : '')
  if (location.hash !== hash) history.replaceState(null, '', hash)
  routeParams.value = params
}
export function routeString(key: string, fallback = '') {
  const value = ref(routeParams.value.get(key) || fallback)
  watch(value, (next) => replaceRouteParams({ [key]: next }))
  watch(
    () => routeParams.value.get(key),
    (next) => {
      if (value.value !== (next || fallback)) value.value = next || fallback
    }
  )
  return value
}
