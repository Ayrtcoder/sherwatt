import { Building2, CircleHelp, Fan, ReceiptText, ShieldAlert, Zap } from 'lucide-react'
import { chartAxis, chartGrid, chartTooltip } from '@/lib/charts'
import { useQuery } from '@tanstack/react-query'
import { Bar, BarChart, CartesianGrid, Rectangle, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, ApiError } from '@/api'
import { EvidenciaModal } from '@/components/EvidenciaModal'
import { EstadoCarga } from '@/components/EstadoCarga'
import { EstadoError } from '@/components/EstadoError'
import { EstadoVacio } from '@/components/EstadoVacio'
import { EtiquetaCerteza } from '@/components/EtiquetaCerteza'
import { MontoSoles } from '@/components/MontoSoles'
import { Tarjeta } from '@/components/Tarjeta'
import { formatMonth } from '@/lib/formatMonth'
import type { GastoArea, GastoMes, Plata } from '@/types/api'

const soles = new Intl.NumberFormat('es-PE', { style: 'currency', currency: 'PEN', minimumFractionDigits: 0, maximumFractionDigits: 20 })
const axisNumber = new Intl.NumberFormat('es-PE', { notation: 'compact', maximumFractionDigits: 1 })
const charges = [
  { key: 'electricidad', label: 'Electricidad', color: '--active-teal' },
  { key: 'demanda', label: 'Uso a la vez (demanda)', color: '--chart-secondary' },
  { key: 'multas', label: 'Multas', color: '--critical' },
  { key: 'otros', label: 'Otros cobros', color: '--secondary-text' },
] as const

function Swatch({ color }: { color: string }) {
  return <span aria-hidden="true" className="size-3 shrink-0 rounded-sm" style={{ backgroundColor: color }} />
}

function AreaSpend({ areas, estimated }: { areas: GastoArea[]; estimated: boolean }) {
  const highest = areas.reduce<GastoArea | undefined>((current, area) =>
    !current || area.soles_mes > current.soles_mes ? area : current, undefined)

  return (
    <Tarjeta className="space-y-4">
      <div>
        <h3 className="font-heading text-lg font-bold">Gasto por área</h3>
        {estimated && <p className="text-sm text-muted-foreground">La distribución por área es estimada.</p>}
      </div>
      {areas.length ? (
        <ul className="divide-y divide-border" aria-label="Gasto mensual y participación por área">
          {areas.map(({ area, tablero, soles_mes, porcentaje }, index) => {
            const label = area.toLowerCase()
            const Icon = label.includes('aire') ? Fan : label.includes('emergencia') ? ShieldAlert : label.includes('sin medir') ? CircleHelp : Building2
            const leading = highest === areas[index] && soles_mes > 0
            return (
              <li key={tablero ?? area} className="flex items-start gap-3 py-3">
                <span className="icon-tile"><Icon aria-hidden="true" className="size-5" /></span>
                <div className="min-w-0 flex-1 space-y-2">
                  <div className="flex flex-wrap justify-between gap-x-3 gap-y-1">
                    <p className="wrap-anywhere font-semibold">{area}{leading && <span className="ml-2 text-xs text-primary">Mayor gasto</span>}</p>
                    <p className="text-sm font-semibold tabular-nums">{soles.format(soles_mes)} al mes · {porcentaje} %</p>
                  </div>
                  <div aria-hidden="true" className="h-2 overflow-hidden rounded-full bg-background">
                    <div className={leading ? 'h-full rounded-full bg-primary' : 'h-full rounded-full bg-[var(--chart-secondary)]'} style={{ width: `${Math.max(0, Math.min(100, porcentaje))}%` }} />
                  </div>
                  {tablero && <details className="text-xs text-muted-foreground"><summary className="cursor-pointer">Tablero eléctrico</summary><p className="mt-1 wrap-anywhere">{tablero}</p></details>}
                </div>
              </li>
            )
          })}
        </ul>
      ) : <EstadoVacio titulo="Sin reparto por área" descripcion="Todavía no hay datos para mostrar cómo se distribuye el gasto." />}
    </Tarjeta>
  )
}

function MonthlySpend({ months }: { months: GastoMes[] }) {
  const highest = months.reduce<GastoMes | undefined>((current, month) => !current || month.total > current.total ? month : current, undefined)
  return (
    <Tarjeta className="space-y-4">
      <h3 className="font-heading text-lg font-semibold">Evolución mensual del recibo</h3>
      <p className="text-sm text-muted-foreground">Cada barra muestra los cobros del mes en soles. La demanda es el cobro por cuánta electricidad usas a la vez.</p>
      {months.length > 1 && highest && <p className="text-sm"><strong>{formatMonth(highest.mes, true)}</strong> registró el mayor gasto del periodo.</p>}
      {months.length ? (
        <>
          <ul className="flex flex-wrap gap-x-4 gap-y-2 text-sm" aria-label="Tipos de cobro">
            {charges.map(({ key, label, color }) => <li key={key} className="flex items-center gap-2"><Swatch color={`var(${color})`} />{label}</li>)}
          </ul>
          <div className="chart-frame h-64 min-w-0" role="group" aria-label="Barras apiladas de cobros en soles por mes. Los montos exactos están en la tabla debajo.">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={months} accessibilityLayer stackOffset="sign" margin={{ top: 8, right: 8, bottom: 4, left: 0 }}>
                <CartesianGrid {...chartGrid} />
                <XAxis dataKey="mes" tickFormatter={(month: string) => formatMonth(month)} {...chartAxis} minTickGap={14} />
                <YAxis width={44} tickFormatter={(value: number) => axisNumber.format(value)} {...chartAxis} />
                <Tooltip {...chartTooltip} labelFormatter={(month) => typeof month === 'string' ? formatMonth(month, true) : month}
                  formatter={(value, name) => [typeof value === 'number' ? soles.format(value) : value, name]} />
                {charges.map(({ key, label, color }, index) => (
                  <Bar
                    key={key}
                    dataKey={key}
                    name={label}
                    stackId="recibo"
                    fill={`var(${color})`}
                    stroke="none"
                    isAnimationActive={false}
                    shape={({ x, y, width, height, fill, payload }: {
                      x: number; y: number; width: number; height: number; fill?: string; payload?: GastoMes
                    }) => {
                      if (!payload || height === 0) return null
                      const sign = Math.sign(payload[key])
                      const outer = !charges.slice(index + 1).some((later) => Math.sign(payload[later.key]) === sign)
                      return <Rectangle x={x} y={y} width={width} height={height} fill={fill} stroke="none" radius={outer ? [4, 4, 0, 0] : 0} />
                    }}
                  />
                ))}
              </BarChart>
            </ResponsiveContainer>
          </div>
          <details className="disclosure">
            <summary>Explorar detalle mensual</summary>
            <div className="mt-3 overflow-x-auto rounded-control focus-visible:outline" tabIndex={0} role="region" aria-label="Tabla del recibo mensual en soles">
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
          </details>
        </>
      ) : <EstadoVacio titulo="Sin recibos para mostrar" descripcion="Todavía no hay cobros mensuales disponibles para esta sede." />}
    </Tarjeta>
  )
}

export default function GastoSede({ siteId, onActions }: { siteId: number; onActions?: (id: number) => void }) {
  const money = useQuery({ queryKey: ['sede', siteId, 'plata'], queryFn: () => api.obtenerPlata(siteId), retry: false, retryOnMount: false })

  const actions = useQuery({ queryKey: ['sede', siteId, 'acciones'], queryFn: () => api.obtenerAcciones(siteId), enabled: Boolean(onActions), retry: false, retryOnMount: false })

  return (
    <>
      <EstadoCarga activo={money.isPending || (money.isFetching && !money.data)} mensaje="Cargando el gasto de la sede…" />
      {money.isError && !money.isFetching && (
        <Tarjeta><EstadoError mensaje={money.error instanceof ApiError ? money.error.message : 'No pudimos cargar el gasto.'} onReintentar={() => void money.refetch()} /></Tarjeta>
      )}
      {money.data && <GastoContenido data={money.data} siteId={siteId} actionIds={actions.data?.map((action) => action.hallazgo_id)} onActions={onActions} />}
    </>
  )
}

function GastoContenido({ data, siteId, actionIds, onActions }: { data: Plata; siteId: number; actionIds?: number[]; onActions?: (id: number) => void }) {
  const { promedio_mensual, total_periodo, por_area, por_mes, hallazgos, es_estimado } = data
  const hasBills = por_mes.length > 0
  if (!hasBills && !por_area.length && !hallazgos.length) {
    return <Tarjeta><EstadoVacio titulo="Todavía no hay datos de gasto" descripcion="Cuando haya información de esta sede, podrás revisar sus recibos y cómo se reparte el gasto." /></Tarjeta>
  }

  return (
    <>
      {hasBills && (
        <Tarjeta className="space-y-3 bg-foreground p-5 text-card sm:p-6">
          <h3 className="flex items-center gap-2 font-heading font-semibold"><Zap aria-hidden="true" className="size-5 text-[var(--smart-mint)]" /> Gasto mensual promedio</h3>
          <MontoSoles monto={promedio_mensual} className="text-card sm:text-5xl" />
          <dl><dt className="text-sm text-[var(--smart-mint)]">Total del periodo</dt><dd><MontoSoles monto={total_periodo} className="text-xl text-card" /></dd></dl>
        </Tarjeta>
      )}
      <AreaSpend areas={por_area} estimated={es_estimado} />
      <MonthlySpend months={por_mes} />
      {hallazgos.length > 0 && (
        <section aria-labelledby="money-findings" className="space-y-3">
          <h3 id="money-findings" className="font-heading text-lg font-semibold">Hallazgos sobre el gasto</h3>
          {hallazgos.map((finding) => (
            <Tarjeta key={finding.id} id={`case-${finding.id}`} tabIndex={-1} className="space-y-3">
              <h4 className="flex items-start gap-2 font-heading font-semibold"><ReceiptText aria-hidden="true" className="mt-0.5 size-5 shrink-0 text-primary" />{finding.titulo ?? 'Hallazgo sin título disponible'}</h4>
              <MontoSoles monto={finding.soles_mes} textoSinMonto="Sin costo directo" />
              <EtiquetaCerteza certeza={finding.certeza} />
              <details className="disclosure">
                <summary>Explorar explicación</summary>
                <p className="mt-2">{finding.explicacion ?? 'La explicación de este hallazgo aún no está disponible.'}</p>
                {finding.nota_certeza && <p className="mt-2 text-muted-foreground">{finding.nota_certeza}</p>}
              </details>
              <div className="flex flex-wrap gap-2">
                {finding.evidencia_url && <EvidenciaModal siteId={siteId} findingId={finding.id} title={finding.titulo ?? 'Hallazgo sobre el gasto'} finding={finding} />}
                {actionIds?.includes(finding.id) && onActions && <button type="button" className="rounded-control px-3 py-2 font-semibold text-primary hover:bg-[var(--chart-hover)]" onClick={() => onActions(finding.id)}>Ver acciones relacionadas</button>}
              </div>
            </Tarjeta>
          ))}
        </section>
      )}
    </>
  )
}
