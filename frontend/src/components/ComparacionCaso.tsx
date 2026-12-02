import { useQuery } from '@tanstack/react-query'
import { evidenceQuery } from '@/lib/evidenceQuery'
import type { Evidencia } from '@/types/api'

const number = new Intl.NumberFormat('es-PE', { maximumFractionDigits: 20 })
const comparisons: Partial<Record<string, { series: readonly string[]; labels: readonly string[] }>> = {
  noches_anomalas: { series: ['Noche típica', 'Las mejores noches'], labels: ['Noche típica', 'Mejores noches registradas'] },
  banco_condensadores: { series: ['Compensa hoy', 'Tamaño según el plano'], labels: ['Compensación medida', 'Capacidad según el plano'] },
  equipo_apagado: { series: ['Promedio del día', 'Consumo típico'], labels: ['Uso registrado', 'Uso habitual'] },
  limite_contrato: { series: ['Horario caro', 'Fuera del horario caro', 'Aviso (95 %)'], labels: ['Horario caro', 'Fuera del horario caro', 'Referencia de aviso'] },
  cobro_vad: { series: ['Cobrado en el recibo', 'Lo máximo que usaste'], labels: ['Base del cobro', 'Mayor uso medido'] },
}

export function ComparacionCaso({ siteId, findingId, detector }: { siteId: number; findingId: number; detector: string }) {
  const query = useQuery({ ...evidenceQuery(siteId, findingId), enabled: Object.hasOwn(comparisons, detector) || detector === 'plano_vs_real' })
  return query.data && <ComparacionEvidencia evidence={query.data} detector={detector} />
}

export function ComparacionEvidencia({ evidence, detector }: { evidence: Evidencia; detector?: string }) {
  const comparison = detector ? comparisons[detector] : undefined
  if (evidence.tipo === 'recibo') {
    const entry = evidence.lineas[0]
    if (!entry) return null
    return <p className="rounded-control bg-[var(--chart-hover)] p-3 text-sm">
      {entry.concepto} · {entry.mes} · <strong>S/ {number.format(entry.monto_soles)}</strong>
    </p>
  }

  if (evidence.tipo === 'plano') {
    const element = evidence.elementos.find((item) => item.valor_medido !== null)
    if (!element || element.valor_medido === null) return null
    return <Comparison label={element.elemento} unit={element.unidad} values={[
      { label: 'Medición', value: element.valor_medido },
      { label: 'Según el plano', value: element.valor_diseno },
    ]} />
  }

  if (!comparison) return null
  const series = comparison.series.map((name) => evidence.series.find((item) => item.nombre === name))
  const snapshot = series[0]?.puntos.find(({ x, y }) => y !== null &&
    series.slice(1).every((item) => item?.puntos.some((point) => point.x === x && point.y !== null)))
  if (!snapshot) return null
  const values = series.flatMap((item, index) => {
    const value = item?.puntos.find(({ x, y }) => x === snapshot.x && y !== null)?.y
    return value == null ? [] : [{ label: comparison.labels[index], value }]
  })

  const periodReference = detector === 'noches_anomalas' && series.every((item, index) =>
    item?.puntos.every(({ y }) => y === null || y === values[index]?.value))
  return <Comparison label={periodReference ? 'Referencias del periodo' : `Registro de referencia · ${snapshot.x}`} unit={evidence.unidad} values={values} />
}

function Comparison({ label, unit, values }: { label: string; unit: string; values: { label: string; value: number }[] }) {
  const max = Math.max(...values.map(({ value }) => value))
  if (max <= 0 || values.some(({ value }) => value < 0)) return null
  return (
    <div className="space-y-2 rounded-control bg-background p-3 text-sm">
      <p className="wrap-anywhere font-semibold">{label}</p>
      <ul className="space-y-2">
        {values.map(({ label, value }, index) => (
          <li key={label} className="space-y-1">
            <span>{label}</span>
            <div aria-hidden="true" className="h-2 overflow-hidden rounded-full bg-muted">
              <div className={index === 0 ? 'h-full rounded-full bg-primary' : 'h-full rounded-full bg-[var(--chart-secondary)]'} style={{ width: `${value / max * 100}%` }} />
            </div>
          </li>
        ))}
      </ul>
      <details className="text-muted-foreground">
        <summary className="cursor-pointer font-medium">Ver valores de esta comparación</summary>
        <ul className="mt-1">{values.map(({ label, value }) => <li key={label}>{label} · {number.format(value)} {unit}</li>)}</ul>
      </details>
    </div>
  )
}
