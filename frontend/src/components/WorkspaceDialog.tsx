import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { ReactNode, RefObject } from 'react'
import { motionTime } from './motionTime'

interface WorkspaceDialogProps {
  open: boolean
  labelledBy: string
  variant?: 'workspace' | 'source'
  className?: string
  onClose: () => void
  fallbackFocus?: RefObject<HTMLElement>
  children: ReactNode
}

export default function WorkspaceDialog({ open, labelledBy, variant = 'workspace', className = '', onClose, fallbackFocus, children }: WorkspaceDialogProps) {
  const dialog = useRef<HTMLDialogElement>(null)
  const lastContent = useRef<ReactNode>(null)
  const [retainContent, setRetainContent] = useState(open)

  // Retain the last open content while the native top layer fades out.
  useLayoutEffect(() => {
    if (open) lastContent.current = children
  }, [open, children])

  useLayoutEffect(() => {
    if (!open) return
    setRetainContent(true)
    const element = dialog.current
    const previousFocus = document.activeElement as HTMLElement | null
    const previousOverflow = document.body.style.overflow

    if (element) {
      element.inert = false
      element.removeAttribute('aria-hidden')
      element.showModal()
    }
    element?.querySelector<HTMLElement>('[data-initial-focus]')?.focus({ preventScroll: true })
    document.body.style.overflow = 'hidden'
    return () => {
      if (element) {
        element.close()
        element.inert = true
      }
      document.body.style.overflow = previousOverflow
      previousFocus?.focus({ preventScroll: true })
      if (document.activeElement !== previousFocus) fallbackFocus?.current?.focus({ preventScroll: true })
      element?.setAttribute('aria-hidden', 'true')
    }
  }, [open, fallbackFocus])

  useEffect(() => {
    if (open || !retainContent) return
    const duration = dialog.current ? motionTime(getComputedStyle(dialog.current).transitionDuration) : 0
    const delay = duration ? duration + 20 : 0
    const timer = window.setTimeout(() => {
      lastContent.current = null
      setRetainContent(false)
    }, delay)
    return () => window.clearTimeout(timer)
  }, [open, retainContent])

  return (
    <dialog
      ref={dialog}
      className={`${variant === 'source' ? 'kb-dialog' : 'enterprise-dialog'} ${className}`}
      aria-labelledby={labelledBy}
      onCancel={event => {
        event.preventDefault()
        onClose()
      }}
      onClick={event => {
        if (event.target !== event.currentTarget) return
        const bounds = event.currentTarget.getBoundingClientRect()
        if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) onClose()
      }}
    >
      {open ? children : retainContent && lastContent.current}
    </dialog>
  )
}
