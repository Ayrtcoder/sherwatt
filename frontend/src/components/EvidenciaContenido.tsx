import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ComparacionEvidencia } from '@/components/ComparacionCaso'
import { chartAxis, chartGrid, chartTooltip } from '@/lib/charts'
import { EstadoVacio } from '@/components/EstadoVacio'
import { MontoSoles } from '@/components/MontoSoles'
import { formatEvidenceDate } from '@/lib/formatMonth'
import { formatSoles } from '@/lib/formatSoles'
import type { Evidencia, Hallazgo } from '@/types/api'

const number = new Intl.NumberFormat('es-PE', { maximumFractionDigits: 20 })
const colors = ['--deep-petrol', '--active-teal', '--critical', '--secondary-text', '--warning-text']
const patterns = ['0', '6 3', '2 3', '9 3 2 3']

type ChartEvidence = Extract<Evidencia, { tipo: 'serie' | 'barras' }>
type FindingContext = Pick<Hallazgo, 'detector' | 'explicacion' | 'nota_certeza' | 'certeza'>
type Reading = { tipo: ChartEvidence['tipo']; text: string; series: string; focus: string }

const readings: Partial<Record<string, Reading>> = {
  noches_anomalas: { tipo: 'serie', text: 'Compara cuánta electricidad se usó con la sede cerrada en cada noche, en una noche típica y en las mejores noches.', series: 'Promedio de la noche', focus: 'la línea del promedio de cada noche y cómo se compara con la noche típica' },
  equipo_apagado: { tipo: 'serie', text: 'Compara lo que registró el sensor cada día de tienda abierta con el uso habitual del equipo.', series: 'Promedio del día', focus: 'la línea del promedio del día y los tramos por debajo del uso típico' },
  limite_contrato: { tipo: 'barras', text: 'Muestra qué tan cerca quedó el mayor uso de electricidad del límite del contrato, dentro y fuera del horario caro.', series: 'Fuera del horario caro', focus: 'las barras del horario menos caro en relación con la referencia de aviso' },
  cobro_vad: { tipo: 'barras', text: 'Compara la cantidad que se tomó como base para cobrar el uso de la red con el mayor uso que quedó registrado.', series: 'Cobrado en el recibo', focus: 'las barras de lo cobrado en el recibo y su diferencia con el uso registrado' },
  banco_condensadores: { tipo: 'serie', text: 'Compara lo que necesitan los equipos, lo que compensa el equipo que evita la multa y su capacidad según el plano.', series: 'Compensa hoy', focus: 'la línea de lo que compensa hoy frente a la referencia del plano' },
}

const unitHelp: Partial<Record<string, string>> = {
  kW: 'Los kW indican cuánta electricidad se usa a la vez, de acuerdo con el periodo mostrado.',
  kVAr: 'Los kVAr indican la potencia que algunos equipos necesitan para funcionar y que el equipo antimulta ayuda a compensar.',
  kWh: 'Los kWh indican cuánta electricidad se usó en total durante el periodo.',
  '% del contrato': 'El 100 % representa el límite de electricidad de tu contrato.',
  'USD/MWh': 'Indica cuántos dólares se cobran por cada unidad de electricidad.',
  'factor de potencia': 'Indica qué tan bien aprovecha la electricidad el equipo. Un valor de 1 indica que no hay desperdicio según esta medida.',
}

const descriptions: Record<Evidencia['tipo'], string> = {
  serie: 'Cada punto representa un registro en el tiempo. Puedes consultar los valores exactos en el detalle de mediciones.',
  barras: 'Las barras permiten comparar los valores de las categorías que aparecen en la leyenda.',
  recibo: 'Aquí están los conceptos que aparecen en el recibo, con el mes y el importe de cada cobro en soles, incluido el impuesto.',
  plano: 'La tabla compara lo que indica el plano con lo que se pudo medir para cada elemento.',
}

function ChartEvidence({ evidence, highlightedSeries }: { evidence: ChartEvidence; highlightedSeries?: string }) {
  const { series, unidad, tipo } = evidence
  const monetary = unidad === 'S/'
  const formatValue = (value: number) => monetary ? formatSoles(value) : number.format(value)
  const rows = new Map<string, Record<string, string | number | null>>()

  for (const [index, serie] of series.entries()) {
    const occurrences = new Map<string, number>()
    for (const { x, y } of serie.puntos) {
      const occurrence = occurrences.get(x) ?? 0
      occurrences.set(x, occurrence + 1)
      const key = JSON.stringify([x, occurrence])
      const row = rows.get(key) ?? { label: x }
      row[`serie${index}`] = y
      rows.set(key, row)
    }
  }

  if (rows.size === 0) return <EstadoVacio titulo="Sin valores para mostrar" descripcion="La fuente no contiene puntos para esta pista." />

  const data = [...rows.values()]
  const chartType = tipo === 'serie' ? 'Gráfico temporal de líneas' : 'Gráfico de barras'
  const Chart = tipo === 'serie' ? LineChart : BarChart
  const hasValues = series.some(({ puntos }) => puntos.some(({ y }) => y !== null))

  return (
    <>
      <p className="text-sm text-muted-foreground">Unidad: {unidad || 'sin unidad especificada'}. Los valores exactos están en el detalle de mediciones.</p>
      {hasValues && (
        <div className="chart-frame h-64 min-w-0" role="group" aria-label={`${chartType} en ${unidad || 'la unidad de origen'}. Consulta el detalle de mediciones para leer los valores.`}>
          <ResponsiveContainer width="100%" height="100%">
            <Chart data={data} accessibilityLayer margin={{ top: 8, right: 8, bottom: 4, left: 0 }}>
              <CartesianGrid {...chartGrid} />
              <XAxis dataKey="label" minTickGap={16} tickFormatter={(label: string) => formatEvidenceDate(label, true)} {...chartAxis} />
              <YAxis width={monetary ? 'auto' : 46} tickFormatter={monetary ? (value: number) => formatSoles(value) ?? '' : undefined} {...chartAxis} />
              <Tooltip {...chartTooltip} filterNull={false}
                labelFormatter={(label) => typeof label === 'string' ? formatEvidenceDate(label) : label}
                formatter={(value, name) => [
                  typeof value === 'number' ? (monetary ? formatValue(value) : `${formatValue(value)} ${unidad}`) : 'Sin medición',
                  name,
                ]} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              {series.map(({ nombre, puntos }, index) => {
                const color = `var(${colors[index % colors.length]})`
                const key = `serie${index}`
                const highlighted = nombre === highlightedSeries
                return tipo === 'serie' ? (
                  <Line key={key} dataKey={key} name={nombre} stroke={color} strokeWidth={highlighted ? 3 : 2} strokeDasharray={patterns[index % patterns.length]} dot={puntos.length <= 24 ? { r: 2, fill: color, stroke: "none" } : false} activeDot={{ r: 4, fill: color, stroke: "var(--surface)", strokeWidth: 1 }} connectNulls={false} isAnimationActive={false} />
                ) : <Bar key={key} dataKey={key} name={nombre} fill={color} stroke="none" radius={[3, 3, 0, 0]} isAnimationActive={false} />
              })}
            </Chart>
          </ResponsiveContainer>
        </div>
      )}
      <details className="rounded-control border border-border p-3">
        <summary className="cursor-pointer font-medium">Detalle de mediciones</summary>
        <div className="mt-3 space-y-4">
          {series.map(({ nombre, puntos }, index) => (
            <table key={index} className="w-full table-fixed text-left text-sm">
              <caption className="pb-1 text-left font-medium">{nombre}</caption>
              <thead><tr className="border-b border-border"><th scope="col" className="py-1">Referencia</th><th scope="col" className="py-1 text-right">Valor ({unidad})</th></tr></thead>
              <tbody>{puntos.map(({ x, y }, pointIndex) => (
                <tr key={pointIndex} className="border-b border-border last:border-0">
                  <th scope="row" className="wrap-anywhere py-1 pr-2 font-normal">{formatEvidenceDate(x)}</th>
                  <td className="wrap-anywhere py-1 text-right tabular-nums">{y === null ? 'Sin medición' : formatValue(y)}</td>
                </tr>
              ))}</tbody>
            </table>
          ))}
        </div>
      </details>
    </>
  )
}

export function EvidenciaContenido({ evidence, finding }: { evidence: Evidencia; finding?: FindingContext }) {
  const reading = finding ? readings[finding.detector] : undefined
  const chart = evidence.tipo === 'serie' || evidence.tipo === 'barras' ? evidence : null
  const hasReading = reading && chart?.tipo === reading.tipo
  const highlighted = hasReading && chart.series.length > 1 && chart.series.some(({ nombre, puntos }) => (
    nombre === reading.series && puntos.some(({ y }) => y !== null)
  ))
  const units = chart ? [chart.unidad] : evidence.tipo === 'plano' ? [...new Set(evidence.elementos.map(({ unidad }) => unidad))] : []

  return (
    <section className="space-y-4" aria-label="Detalle de la pista">
      <h3 className="wrap-anywhere font-heading font-semibold">{evidence.titulo}</h3>
      <div className="space-y-2 rounded-control border border-border bg-background p-3 text-sm">
        <h4 className="font-semibold">¿Qué nos muestra esta pista?</h4>
        <p>{hasReading ? reading.text : descriptions[evidence.tipo]}</p>
        {highlighted && <p><strong>Fíjate en</strong> {reading.focus}.</p>}
        {finding?.certeza === 'probable' && <p className="font-medium text-warning-text">La conclusión es probable y está por verificar.</p>}
        {finding?.nota_certeza && (
          <details className="text-muted-foreground">
            <summary className="cursor-pointer font-medium">Alcance y certeza del hallazgo</summary>
            <p className="mt-1">{finding.nota_certeza}</p>
          </details>
        )}
      </div>
      <ComparacionEvidencia evidence={evidence} detector={finding?.detector} />
      <details className="disclosure">
        <summary>Análisis técnico</summary>
        <div className="mt-3 space-y-4">
          {units.map((unit) => unitHelp[unit] && <p key={unit} className="text-sm text-muted-foreground">{unitHelp[unit]}</p>)}
          {finding?.explicacion && <p className="text-sm">{finding.explicacion}</p>}
          {chart && <ChartEvidence evidence={chart} highlightedSeries={highlighted ? reading.series : undefined} />}
          {evidence.tipo === 'recibo' && (evidence.lineas.length ? (
            <ul className="divide-y divide-border" aria-label="Conceptos e importes del recibo">
              {evidence.lineas.map(({ mes, concepto, monto_soles }, index) => (
                <li key={index} className="flex flex-wrap items-baseline justify-between gap-2 py-2">
                  <div className="min-w-0"><p className="wrap-anywhere font-medium">{concepto}</p><p className="text-sm text-muted-foreground">{formatEvidenceDate(mes)}</p></div>
                  <MontoSoles monto={monto_soles} className="text-lg" />
                </li>
              ))}
            </ul>
          ) : <EstadoVacio titulo="Sin conceptos para mostrar" descripcion="La fuente no incluye líneas del recibo para esta pista." />)}
          {evidence.tipo === 'plano' && (evidence.elementos.length ? (
            <table className="w-full table-fixed text-left text-sm">
              <caption className="pb-2 text-left text-muted-foreground">Comparación entre el plano y lo que se midió</caption>
              <thead><tr className="border-b border-border"><th scope="col" className="pb-2">Elemento</th><th scope="col" className="pb-2 text-right">Diseño</th><th scope="col" className="pb-2 text-right">Medido</th></tr></thead>
              <tbody>{evidence.elementos.map(({ elemento, valor_diseno, valor_medido, unidad }, index) => (
                <tr key={index} className="border-b border-border last:border-0">
                  <th scope="row" className="wrap-anywhere py-2 pr-2 font-medium">{elemento}</th>
                  <td className="wrap-anywhere py-2 text-right tabular-nums">{number.format(valor_diseno)} {unidad}</td>
                  <td className="wrap-anywhere py-2 text-right tabular-nums">{valor_medido === null ? 'Sin medición' : `${number.format(valor_medido)} ${unidad}`}</td>
                </tr>
              ))}</tbody>
            </table>
          ) : <EstadoVacio titulo="Sin elementos para comparar" descripcion="La fuente no incluye elementos del plano para esta pista." />)}
          <p className="wrap-anywhere text-sm text-muted-foreground"><strong>Fuente:</strong> {evidence.fuente}</p>
        </div>
      </details>
    </section>
  )
}
