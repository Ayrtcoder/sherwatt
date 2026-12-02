const peruNumber = new Intl.NumberFormat('es-PE', { maximumFractionDigits: 2 })

// Cifras como los soles: espacio entre millares y coma decimal (es-PE de Intl usa punto).
export function formatNumber(value: number): string {
  if (!Number.isFinite(value)) return 'Sin dato'

  const digits = peruNumber.formatToParts(Math.abs(value))
    .map(({ type, value: part }) => type === 'group' ? ' ' : type === 'decimal' ? ',' : part)
    .join('')
  return `${value < 0 && digits !== '0' ? '-' : ''}${digits}`
}
