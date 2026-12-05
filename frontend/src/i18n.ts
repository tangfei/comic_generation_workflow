import { ref, watch } from 'vue'
import { en } from './locales/en'

export type UiLocale = 'zh-CN' | 'en'
const storageKey = 'comic-workflow.locale'

function initialLocale(): UiLocale {
  try {
    const stored = localStorage.getItem(storageKey)
    if (stored === 'zh-CN' || stored === 'en') return stored
  } catch {
    // Storage can be disabled by the browser.
  }
  return typeof navigator !== 'undefined' && navigator.language.startsWith('en') ? 'en' : 'zh-CN'
}

export const locale = ref<UiLocale>(initialLocale())
watch(
  locale,
  (value) => {
    if (typeof document !== 'undefined') document.documentElement.lang = value
    try {
      localStorage.setItem(storageKey, value)
    } catch {
      // The current session still keeps the selected language.
    }
  },
  { immediate: true }
)

export function uiText(
  key: string | null | undefined,
  values: Record<string, string | number> = {}
) {
  const source = key ?? ''
  const translated = locale.value === 'en' ? (en[source] ?? source) : source
  return translated.replace(/\{([a-zA-Z][\w]*)\}/g, (match, name) =>
    Object.hasOwn(values, name) ? String(values[name]) : match
  )
}
