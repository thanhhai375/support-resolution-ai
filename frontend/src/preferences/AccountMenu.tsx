import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Menu, Moon, Sun } from 'lucide-react'
import { updateSettings, useSettings } from './settings'

export default function AccountMenu({ children }: { children: ReactNode }) {
  const { theme, language } = useSettings()
  const en = language === 'en'
  const [open, setOpen] = useState(false)
  const container = useRef<HTMLDivElement>(null)
  const toggle = useRef<HTMLButtonElement>(null)

  useLayoutEffect(() => {
    if (open) container.current?.scrollIntoView({ block: 'nearest' })
  }, [open])

  useEffect(() => {
    if (!open) return
    function outside(event: Event) {
      // Collapsing the sidebar content before click can move the link under the pointer.
      if (event.type !== 'click' && event.target instanceof Element && event.target.closest('.sidebar .nav-item')) return
      if (event.target instanceof Node && !container.current?.contains(event.target)) setOpen(false)
    }
    function escape(event: KeyboardEvent) {
      if (event.key !== 'Escape') return
      event.stopPropagation()
      setOpen(false)
      toggle.current?.focus()
    }
    document.addEventListener('keydown', escape)
    document.addEventListener('pointerdown', outside)
    document.addEventListener('click', outside)
    document.addEventListener('focusin', outside)
    return () => {
      document.removeEventListener('keydown', escape)
      document.removeEventListener('pointerdown', outside)
      document.removeEventListener('click', outside)
      document.removeEventListener('focusin', outside)
    }
  }, [open])

  const title = en ? 'Preferences' : 'Tùy chỉnh'
  return <div className="sidebar-account" ref={container}>
    {children}
    <button type="button" className="logout-button account-toggle" ref={toggle}
      aria-controls="account-options" aria-expanded={open} title={title} aria-label={title}
      onClick={() => setOpen(!open)}><Menu size={19} aria-hidden /></button>
    <div id="account-options" hidden={!open}>
      <fieldset>
        <legend>{en ? 'Appearance' : 'Giao diện'}</legend>
        <button type="button" aria-pressed={theme === 'light'} onClick={() => updateSettings({ theme: 'light' })}><Sun size={15} aria-hidden />{en ? 'Light' : 'Sáng'}</button>
        <button type="button" aria-pressed={theme === 'dark'} onClick={() => updateSettings({ theme: 'dark' })}><Moon size={15} aria-hidden />{en ? 'Dark' : 'Tối'}</button>
      </fieldset>
      <fieldset>
        <legend>{en ? 'Language' : 'Ngôn ngữ'}</legend>
        <button type="button" lang="vi" aria-pressed={!en} onClick={() => updateSettings({ language: 'vi' })}>Tiếng Việt</button>
        <button type="button" lang="en" aria-pressed={en} onClick={() => updateSettings({ language: 'en' })}>English</button>
      </fieldset>
    </div>
  </div>
}
