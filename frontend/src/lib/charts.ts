export const chartAxis = {
  axisLine: { stroke: 'var(--border)' },
  tickLine: false,
  tick: { fill: 'var(--secondary-text)', fontSize: 11 },
} as const

export const chartGrid = { vertical: false, stroke: 'var(--active-teal)', strokeOpacity: 0.16 }
export const chartTooltip = {
  cursor: { fill: 'var(--chart-hover)', stroke: 'var(--primary)', strokeOpacity: 0.24 },
  contentStyle: {
    background: 'var(--surface)',
    border: '1px solid var(--border)',
    borderRadius: 'var(--radius)',
    boxShadow: 'var(--surface-shadow)',
    fontSize: '0.8125rem',
    whiteSpace: 'normal' as const,
  },
  labelStyle: { fontWeight: 700, color: 'var(--foreground)' },
  itemStyle: { color: 'var(--foreground)', fontVariantNumeric: 'tabular-nums' },
}
