import { createContext, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { motionTime } from './motionTime'

export const CountProgress = createContext(1)

export default function CountUp({ enabled, children }: { enabled: boolean; children: ReactNode }) {
  const [progress, setProgress] = useState(1)
  const played = useRef(false)

  useLayoutEffect(() => {
    if (!enabled || played.current) {
      setProgress(1)
      return
    }

    const preference = matchMedia('(prefers-reduced-motion: reduce)')
    if (preference.matches || typeof KeyframeEffect === 'undefined' || typeof Animation === 'undefined') {
      played.current = true
      return
    }

    const style = getComputedStyle(document.documentElement)
    const effect = new KeyframeEffect(null, [], {
      duration: motionTime(style.getPropertyValue('--motion-count'), 550),
      easing: style.getPropertyValue('--songnhat-ease').trim() || 'ease-out',
      fill: 'both',
    })
    const animation = new Animation(effect, document.timeline)
    let frame: number

    function finish() {
      played.current = true
      cancelAnimationFrame(frame)
      animation.cancel()
      setProgress(1)
    }

    function tick() {
      played.current = true
      const next = effect.getComputedTiming().progress ?? 0
      if (next >= 1) {
        finish()
        return
      }
      setProgress(next)
      frame = requestAnimationFrame(tick)
    }

    setProgress(0)
    animation.play()
    frame = requestAnimationFrame(tick)
    preference.addEventListener('change', finish)
    return () => {
      cancelAnimationFrame(frame)
      animation.cancel()
      preference.removeEventListener('change', finish)
    }
  }, [enabled])

  return <CountProgress.Provider value={enabled ? progress : 1}>{children}</CountProgress.Provider>
}
