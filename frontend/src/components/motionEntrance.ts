import { motionTime } from './motionTime'

export function animateEntrance(elements: Iterable<Element>, root: Element) {
  const preference = matchMedia('(prefers-reduced-motion: reduce)')
  if (preference.matches || !Element.prototype.animate) return () => {}

  const style = getComputedStyle(root)
  const duration = motionTime(style.getPropertyValue('--motion-enter'), 400)
  const stagger = motionTime(style.getPropertyValue('--motion-stagger'), 55)
  const travel = style.getPropertyValue('--motion-travel').trim() || '18px'
  const easing = style.getPropertyValue('--motion-ease').trim() || 'ease-out'
  const animations = Array.from(elements, (node, index) => node.animate([
    { opacity: .45, transform: `translateY(${travel})` },
    { opacity: 1, transform: 'translateY(0)' },
  ], { duration, delay: Math.min(index, 3) * stagger, easing, fill: 'backwards' }))

  function cancel() { animations.forEach(animation => animation.cancel()) }
  preference.addEventListener('change', cancel)
  return () => {
    preference.removeEventListener('change', cancel)
    cancel()
  }
}
