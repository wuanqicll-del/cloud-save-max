import { readonly, ref, type App } from 'vue'

export const themes = [
  { value: 'system', label: '跟随系统', icon: 'settings' },
  { value: 'light', label: '浅色', icon: 'sun' },
  { value: 'dark', label: '深色', icon: 'moon' },
] as const
type Mode = typeof themes[number]['value']
const root = document.documentElement
const media = window.matchMedia('(prefers-color-scheme: dark)')
const mode = ref<Mode>(parse(root.dataset.themeMode))
export const themeMode = readonly(mode)

function parse(value?: string | null): Mode {
  return value === 'dark' || value === 'light' ? value : 'system'
}

function apply() {
  const theme = mode.value === 'system' ? (media.matches ? 'dark' : 'light') : mode.value
  const changed = root.dataset.theme !== theme
  root.dataset.themeMode = mode.value
  root.dataset.theme = theme
  root.style.colorScheme = theme
  try { localStorage.setItem('theme', theme) } catch {}
  if (changed) window.dispatchEvent(new CustomEvent('theme-change', { detail: theme }))
}

export function setTheme(value: Mode) {
  mode.value = value
  // Older builds wrote a resolved color on every visit, not an explicit preference.
  try { localStorage.setItem('themeMode', value) } catch {}
  apply()
}

export function installTheme(app: App) {
  function syncPreference(event: StorageEvent) {
    if (event.key !== 'themeMode' && event.key !== null) return
    mode.value = parse(event.newValue)
    apply()
  }
  apply()
  media.addEventListener('change', apply)
  window.addEventListener('storage', syncPreference)
  window.addEventListener('pageshow', apply)
  app.onUnmount(() => {
    media.removeEventListener('change', apply)
    window.removeEventListener('storage', syncPreference)
    window.removeEventListener('pageshow', apply)
  })
}
