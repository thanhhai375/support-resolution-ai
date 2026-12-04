export function motionTime(value: string, fallback = 0) {
  const time = value.trim().split(',')[0]
  const amount = Number.parseFloat(time)
  if (!Number.isFinite(amount)) return fallback
  return time.endsWith('ms') ? amount : amount * 1000
}
