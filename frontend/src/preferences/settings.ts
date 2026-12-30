import { useSyncExternalStore } from 'react'
import { english } from './english'

type Settings = { theme: 'light' | 'dark', language: 'vi' | 'en' }
const storageKey = 'songnhat.preferences.v1'
const listeners = new Set<() => void>()
let settings: Settings = { theme: 'light', language: 'vi' }

function apply() {
  document.documentElement.dataset.theme = settings.theme
  document.documentElement.lang = settings.language
}

try {
  const saved = JSON.parse(localStorage.getItem(storageKey) ?? 'null')
  if (saved?.theme === 'dark') settings.theme = 'dark'
  if (saved?.language === 'en') settings.language = 'en'
} catch { /* Storage may be blocked or malformed. */ }
apply()

export function updateSettings(change: Partial<Settings>) {
  settings = { ...settings, ...change }
  apply()
  try { localStorage.setItem(storageKey, JSON.stringify(settings)) } catch { /* Session only */ }
  listeners.forEach(notify => notify())
}

function subscribe(notify: () => void) {
  listeners.add(notify)
  return () => { listeners.delete(notify) }
}

export function useSettings() {
  return useSyncExternalStore(subscribe, () => settings)
}

export function useTranslate() {
  return useSettings().language === 'en' ? english : original
}

export function productLabel(name: string, t: (value: string) => string) {
  if (name === 'Chưa xác định' || name === 'Đang tải tên thiết bị…' || name === 'Chưa tải được tên thiết bị') return t(name)
  switch (name.trim().toLowerCase()) {
    case 'motor':
    case 'motors':
    case 'động cơ':
    case 'động cơ (motors)':
      return t('Động cơ')
    case 'drive':
    case 'drives':
    case 'biến tần':
    case 'biến tần (drives)':
      return t('Biến tần')
    default:
      return name
  }
}

function original(value: string) { return value }
