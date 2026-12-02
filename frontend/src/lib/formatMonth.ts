const monthName = new Intl.DateTimeFormat('es-PE', { month: 'long', year: 'numeric', timeZone: 'UTC' })
const shortMonth = new Intl.DateTimeFormat('es-PE', { month: 'short', year: '2-digit', timeZone: 'UTC' })
const longDay = new Intl.DateTimeFormat('es-PE', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' })
const shortDay = new Intl.DateTimeFormat('es-PE', { day: 'numeric', month: 'short', year: '2-digit', timeZone: 'UTC' })

export function formatMonth(month: string, full = false): string {
  const date = new Date(`${month}-01T00:00:00Z`)
  return Number.isNaN(date.getTime()) ? month : (full ? monthName : shortMonth).format(date)
}

export function formatEvidenceDate(value: string, compact = false): string {
  if (/^\d{4}-\d{2}$/.test(value)) return formatMonth(value, !compact)

  const match = /^(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2})(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?$/.exec(value)
  if (!match) return value

  const date = new Date(`${match[1]}T00:00:00Z`)
  if (Number.isNaN(date.getTime()) || date.toISOString().slice(0, 10) !== match[1]) return value

  const day = (compact ? shortDay : longDay).format(date)
  return match[2] ? `${day} · ${match[2]}` : day
}
