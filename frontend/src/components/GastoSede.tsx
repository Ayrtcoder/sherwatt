import { useQuery } from '@tanstack/react-query'
import { Bar, BarChart, CartesianGrid, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, ApiError } from '@/api'
import { EstadoCarga } from '@/components/EstadoCarga'
import { EstadoError } from '@/components/EstadoError'
import { EstadoVacio } from '@/components/EstadoVacio'
import { EtiquetaCerteza } from '@/components/EtiquetaCerteza'
import { MontoSoles } from '@/components/MontoSoles'
import { Tarjeta } from '@/components/Tarjeta'
import { formatMonth } from '@/lib/formatMonth'
import type { GastoArea, GastoMes, Plata } from '@/types/api'

const soles = new Intl.NumberFormat('es-PE', { style: 'currency', currency: 'PEN', maximumFractionDigits: 0 })
const axisNumber = new Intl.NumberFormat('es-PE', { notation: 'compact', maximumFractionDigits: 1 })
const areaColors = ['--active-teal', '--energy-cyan', '--smart-mint', '--secondary-text', '--deep-petrol', '--border']
const charges = [
  { key: 'electricidad', label: 'Electricidad', color: '--active-teal' },
  { key: 'demanda', label: 'Uso a la vez (demanda)', color: '--energy-cyan' },
  { key: 'multas', label: 'Multas', color: '--critical' },
  { key: 'otros', label: 'Otros cobros', color: '--secondary-text' },
] as const

function Swatch({ color }: { color: string }) {
  return <span aria-hidden="true" className="size-3 shrink-0 rounded-sm border border-foreground" style={{ backgroundColor: color }} />
}

function AreaSpend({ areas, estimated }: { areas: GastoArea[]; estimated: boolean }) {
  const data = areas.map((area, index) => ({ ...area, fill: `var(${areaColors[index % areaColors.length]})` }))
  const canChart = areas.some(({ porcentaje }) => porcentaje > 0) && areas.every(({ porcentaje }) => porcentaje >= 0)

  return (
    <Tarjeta className="space-y-4">
      <h3 className="font-heading text-lg font-semibold">Gasto por área</h3>
      {estimated && <p className="text-sm text-muted-foreground">La distribución por área es estimada.</p>}
      {areas.length ? (
        <div className="grid min-w-0 items-center gap-4 sm:grid-cols-2">
          {canChart ? (
            <div className="h-52 min-w-0" role="img" aria-label="Gráfico de dona. La lista detalla el gasto mensual y porcentaje por área.">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart accessibilityLayer={false}>
                  <Pie data={data} dataKey="porcentaje" nameKey="area" innerRadius="55%" outerRadius="82%" stroke="var(--deep-petrol)" isAnimationActive={false} />
                  <Tooltip formatter={(value, name, item) => [
                    typeof item.payload?.soles_mes === 'number' ? `${soles.format(item.payload.soles_mes)} al mes (${value} %)` : `${value} %`, name,
                  ]} />
                </PieChart>
              </ResponsiveContainer>
            </div>
          ) : <p className="text-sm text-muted-foreground">Consulta la distribución en la lista.</p>}
          <ul className="space-y-3" aria-label="Gasto mensual y participación por área">
            {data.map(({ area, tablero, soles_mes, porcentaje, fill }) => (
              <li key={tablero ?? area} className="flex items-start gap-2">
                <div className="mt-1.5 flex"><Swatch color={fill} /></div>
                <div className="min-w-0 flex-1">
                  <p className="wrap-anywhere font-medium">{area}</p>
                  {tablero && <p className="wrap-anywhere text-xs text-muted-foreground">{tablero}</p>}
                  <p className="text-sm text-muted-foreground">{soles.format(soles_mes)} al mes · {porcentaje} %</p>
                </div>
              </li>
            ))}
          </ul>
        </div>
      ) : <EstadoVacio titulo="Sin reparto por área" descripcion="Todavía no hay datos para mostrar cómo se distribuye el gasto." />}
    </Tarjeta>
  )
}

function MonthlySpend({ months }: { months: GastoMes[] }) {
  return (
    <Tarjeta className="space-y-4">
      <h3 className="font-heading text-lg font-semibold">Evolución mensual del recibo</h3>
      <p className="text-sm text-muted-foreground">Cada barra muestra los cobros del mes en soles. La demanda es el cobro por cuánta electricidad usas a la vez.</p>
      {months.length ? (
        <>
          <ul className="flex flex-wrap gap-x-4 gap-y-2 text-sm" aria-label="Tipos de cobro">
            {charges.map(({ key, label, color }) => <li key={key} className="flex items-center gap-2"><Swatch color={`var(${color})`} />{label}</li>)}
          </ul>
          <div className="h-64 min-w-0" role="img" aria-label="Barras apiladas de cobros en soles por mes. Los montos exactos están en la tabla debajo.">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={months} accessibilityLayer={false} stackOffset="sign" margin={{ top: 8, right: 8, bottom: 4, left: 0 }}>
                <CartesianGrid vertical={false} stroke="var(--border)" />
                <XAxis dataKey="mes" tickFormatter={(month: string) => formatMonth(month)} tick={{ fill: 'var(--secondary-text)', fontSize: 11 }} minTickGap={14} />
                <YAxis width={44} tickFormatter={(value: number) => axisNumber.format(value)} tick={{ fill: 'var(--secondary-text)', fontSize: 11 }} />
                <Tooltip labelFormatter={(month) => typeof month === 'string' ? formatMonth(month, true) : month}
                  formatter={(value, name) => [typeof value === 'number' ? soles.format(value) : value, name]} />
                {charges.map(({ key, label, color }) => (
                  <Bar key={key} dataKey={key} name={label} stackId="recibo" fill={`var(${color})`} stroke="var(--deep-petrol)" isAnimationActive={false} />
                ))}
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div className="overflow-x-auto rounded-control focus-visible:outline" tabIndex={0} role="region" aria-label="Tabla del recibo mensual en soles">
            <table className="w-full text-left text-sm">
              <caption className="pb-2 text-left font-medium">Detalle mensual en soles (S/)</caption>
              <thead><tr className="border-b border-border">
                <th scope="col" className="p-2">Mes</th>
                {charges.map(({ key, label }) => <th scope="col" key={key} className="p-2 text-right">{label}</th>)}
                <th scope="col" className="p-2 text-right">Total</th>
              </tr></thead>
              <tbody>{months.map((month) => (
                <tr key={month.mes} className="border-b border-border last:border-0">
                  <th scope="row" className="p-2 font-medium">{formatMonth(month.mes, true)}</th>
                  {charges.map(({ key }) => <td key={key} className="whitespace-nowrap p-2 text-right tabular-nums">{soles.format(month[key])}</td>)}
                  <td className="whitespace-nowrap p-2 text-right font-semibold tabular-nums">{soles.format(month.total)}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        </>
      ) : <EstadoVacio titulo="Sin recibos para mostrar" descripcion="Todavía no hay cobros mensuales disponibles para esta sede." />}
    </Tarjeta>
  )
}

export default function GastoSede({ siteId }: { siteId: number }) {
  const money = useQuery({ queryKey: ['sede', siteId, 'plata'], queryFn: () => api.obtenerPlata(siteId), retry: false, retryOnMount: false })

  return (
    <>
      <EstadoCarga activo={money.isPending || (money.isFetching && !money.data)} mensaje="Cargando el gasto de la sede…" />
      {money.isError && !money.isFetching && (
        <Tarjeta><EstadoError mensaje={money.error instanceof ApiError ? money.error.message : 'No pudimos cargar el gasto.'} onReintentar={() => void money.refetch()} /></Tarjeta>
      )}
      {money.data && <GastoContenido data={money.data} />}
    </>
  )
}

function GastoContenido({ data }: { data: Plata }) {
  const { promedio_mensual, total_periodo, por_area, por_mes, hallazgos, es_estimado } = data
  const hasBills = por_mes.length > 0
  if (!hasBills && !por_area.length && !hallazgos.length) {
    return <Tarjeta><EstadoVacio titulo="Todavía no hay datos de gasto" descripcion="Cuando haya información de esta sede, podrás revisar sus recibos y cómo se reparte el gasto." /></Tarjeta>
  }

  return (
    <>
      {hasBills && (
        <Tarjeta className="space-y-3 bg-[color-mix(in_srgb,var(--smart-mint)_18%,var(--surface))]">
          <h3 className="font-heading font-semibold">Gasto mensual promedio</h3>
          <MontoSoles monto={promedio_mensual} className="sm:text-4xl" />
          <dl><dt className="text-sm text-muted-foreground">Total del periodo</dt><dd><MontoSoles monto={total_periodo} className="text-xl" /></dd></dl>
        </Tarjeta>
      )}
      <AreaSpend areas={por_area} estimated={es_estimado} />
      <MonthlySpend months={por_mes} />
      {hallazgos.length > 0 && (
        <section aria-labelledby="money-findings" className="space-y-3">
          <h3 id="money-findings" className="font-heading text-lg font-semibold">Hallazgos sobre el gasto</h3>
          {hallazgos.map((finding) => (
            <Tarjeta key={finding.id} className="space-y-2">
              <h4 className="font-heading font-semibold">{finding.titulo ?? 'Hallazgo sin título disponible'}</h4>
              <MontoSoles monto={finding.soles_mes} textoSinMonto="Sin costo directo" />
              <EtiquetaCerteza certeza={finding.certeza} />
              <p>{finding.explicacion ?? 'La explicación de este hallazgo aún no está disponible.'}</p>
              {finding.nota_certeza && (
                <details className="text-sm text-muted-foreground">
                  <summary className="cursor-pointer font-medium">Detalle de la certeza</summary>
                  <p className="mt-2">{finding.nota_certeza}</p>
                </details>
              )}
            </Tarjeta>
          ))}
        </section>
      )}
    </>
  )
}
