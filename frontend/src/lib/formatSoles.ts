const wholeNumber = new Intl.NumberFormat('es-PE', { maximumFractionDigits: 0 })

export function formatSoles(amount: number | null): string | null {
  if (amount === null || !Number.isFinite(amount)) return null

  const digits = wholeNumber.formatToParts(Math.abs(amount))
    .map(({ type, value }) => type === 'group' ? ' ' : value)
    .join('')
  return `S/ ${amount < 0 && digits !== '0' ? '-' : ''}${digits}`
}
