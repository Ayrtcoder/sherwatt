import { useQuery } from '@tanstack/react-query'
import { evidenceQuery } from '@/lib/evidenceQuery'
import { formatEvidenceDate } from '@/lib/formatMonth'
import { formatSoles } from '@/lib/formatSoles'
import type { Evidencia, Punto } from '@/types/api'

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
      {entry.concepto} · {formatEvidenceDate(entry.mes)} · <strong>{formatSoles(entry.monto_soles) ?? 'Monto no disponible'}</strong>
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
  if (detector === 'equipo_apagado') {
    const lowest = series[0]?.puntos.reduce<Punto | undefined>((current, point) => {
      if (point.y === null || !Number.isFinite(point.y)) return current
      return current?.y != null && current.y <= point.y ? current : point
    }, undefined)
    if (lowest?.y == null) return null
    const typical = series[1]?.puntos.find(({ x, y }) => x === lowest.x && y !== null && Number.isFinite(y))?.y
    if (typical == null) return null

    const unit = evidence.unidad
    const label = `Día con menor consumo: ${formatEvidenceDate(lowest.x)} · ${number.format(lowest.y)} ${unit} frente a ${number.format(typical)} ${unit} habituales`
    return <Comparison label={label} unit={unit} signed values={[
      { label: comparison.labels[0], value: lowest.y },
      { label: comparison.labels[1], value: typical },
    ]} />
  }

  const snapshot = series[0]?.puntos.find(({ x, y }) => y !== null &&
    series.slice(1).every((item) => item?.puntos.some((point) => point.x === x && point.y !== null)))
  if (!snapshot) return null
  const values = series.flatMap((item, index) => {
    const value = index === 0 ? snapshot.y : item?.puntos.find(({ x, y }) => x === snapshot.x && y !== null)?.y
    return value == null ? [] : [{ label: comparison.labels[index], value }]
  })

  const periodReference = detector === 'noches_anomalas' && series.every((item, index) =>
    item?.puntos.every(({ y }) => y === null || y === values[index]?.value))
  const reference = /^\d{2}:\d{2}$/.test(snapshot.x) ? 'Perfil horario' : 'Registro de referencia'
  return <Comparison label={periodReference ? 'Referencias del periodo' : `${reference} · ${formatEvidenceDate(snapshot.x)}`} unit={evidence.unidad} values={values} />
}

function Comparison({ label, unit, values, signed = false }: { label: string; unit: string; values: { label: string; value: number }[]; signed?: boolean }) {
  const min = Math.min(0, ...values.map(({ value }) => value))
  const max = Math.max(0, ...values.map(({ value }) => value))
  if (!signed && (max === 0 || min < 0)) return null
  const range = max - min || 1
  return (
    <div className="space-y-2 rounded-control bg-background p-3 text-sm">
      <p className="wrap-anywhere font-semibold">{label}</p>
      <ul className="space-y-2">
        {values.map(({ label, value }, index) => (
          <li key={label} className="space-y-1">
            <span>{label}</span>
            <div aria-hidden="true" className="relative h-2 overflow-hidden rounded-full bg-muted">
              {min < 0 && <span className="absolute inset-y-0 w-px bg-muted-foreground" style={{ left: `${-min / range * 100}%` }} />}
              <div className={index === 0 ? 'absolute h-full rounded-full bg-primary' : 'absolute h-full rounded-full bg-[var(--chart-secondary)]'} style={{
                left: `${(Math.min(0, value) - min) / range * 100}%`,
                width: `${Math.abs(value) / range * 100}%`,
              }} />
            </div>
          </li>
        ))}
      </ul>
      <details className="text-muted-foreground">
        <summary className="cursor-pointer font-medium">Ver valores de esta comparación</summary>
        <ul className="mt-1">{values.map(({ label, value }) => (
          <li key={label}>{label} · {unit === 'S/' ? formatSoles(value) : `${number.format(value)} ${unit}`}</li>
        ))}</ul>
      </details>
    </div>
  )
}
