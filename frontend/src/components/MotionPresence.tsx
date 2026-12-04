import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { motionTime } from './motionTime'

export default function MotionPresence({ open, className, role, children }: {
  open: boolean
  className: string
  role?: string
  children: ReactNode
}) {
  const element = useRef<HTMLDivElement>(null)
  const previousContent = useRef<ReactNode>(null)
  const [retained, setRetained] = useState(open)

  useLayoutEffect(() => {
    if (open) {
      previousContent.current = children
      setRetained(true)
    }
    if (element.current) element.current.inert = !open
  }, [open, children])

  useEffect(() => {
    if (open || !retained || !element.current) return
    const duration = motionTime(getComputedStyle(element.current).transitionDuration)
    const timer = window.setTimeout(() => {
      previousContent.current = null
      setRetained(false)
    }, duration ? duration + 20 : 0)
    return () => window.clearTimeout(timer)
  }, [open, retained])

  if (!open && !retained) return null
  return (
    <div ref={element} className={`${className} motion-presence`} role={open ? role : undefined}
      data-closing={open ? undefined : ''} aria-hidden={open ? undefined : true}>
      {open ? children : previousContent.current}
    </div>
  )
}
