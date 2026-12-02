import { useQuery } from '@tanstack/react-query'
import { ArrowRight, Building2, CircleAlert, CircleCheck, Clock } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api, ApiError } from '@/api'
import { EstadoError } from '@/components/EstadoError'
import { MontoSoles } from '@/components/MontoSoles'
import { Tarjeta } from '@/components/Tarjeta'
import type { EtapaSede, SedeResumen } from '@/types/api'

const stages: Record<EtapaSede, string> = {
  consumo: 'Leyendo el consumo',
  plano: 'Revisando el plano eléctrico',
  recibos: 'Leyendo los recibos',
  analisis: 'Analizando los datos',
  textos: 'Preparando los resultados',
  listo: 'Resultados preparados',
}

const status = {
  lista: { label: 'Lista', icon: CircleCheck, tone: 'text-primary' },
  procesando: { label: 'Procesando', icon: Clock, tone: 'text-warning-text' },
  error: { label: 'Con error', icon: CircleAlert, tone: 'text-critical-text' },
}

export function SedeCard({ site }: { site: SedeResumen }) {
  const detail = useQuery({
    queryKey: ['sede', site.id],
    queryFn: () => api.obtenerSede(site.id),
    enabled: site.estado !== 'lista',
    retry: false,
    refetchInterval: (query) => site.estado === 'procesando' &&
      (query.state.data?.estado ?? 'procesando') === 'procesando' ? 1500 : false,
  })
  const latest = detail.data
  const { label, icon: StatusIcon, tone } = status[site.estado]

  return (
    <Tarjeta className="@container flex h-full flex-col gap-4 p-5" aria-labelledby={`site-${site.id}-title`}>
      <div className="flex items-center gap-3">
        <span className="icon-tile"><Building2 aria-hidden="true" className="size-6" /></span>
        <h2 id={`site-${site.id}-title`} className="min-w-0 wrap-anywhere font-semibold">{site.nombre}</h2>
      </div>

      <div role="status" className="space-y-1">
        <p className={`flex items-center gap-2 text-sm font-semibold ${tone}`}>
          <StatusIcon aria-hidden="true" className="size-4 shrink-0" />
          {label}
        </p>
        {site.estado === 'procesando' && latest?.estado === 'procesando' && (
          <p className="text-sm text-muted-foreground">{stages[latest.etapa]}</p>
        )}
        {site.estado === 'error' && latest?.error && <p className="text-sm text-critical-text">{latest.error}</p>}
        {site.estado !== 'lista' && (
          <p className="text-sm text-muted-foreground">
            {site.estado === 'procesando' ? 'Análisis pendiente.' : 'Análisis no disponible.'}
          </p>
        )}
      </div>
      {site.estado !== 'lista' && detail.isError && !detail.isFetching && (
        <EstadoError
          mensaje={detail.error instanceof ApiError ? detail.error.message : 'No pudimos consultar el estado de esta sede.'}
          onReintentar={() => void detail.refetch()}
        />
      )}

      {site.estado === 'lista' && (
        <dl className="grid min-w-0 items-center gap-3 border-t border-border pt-4 @2xl:grid-cols-[1.25fr_1fr_1fr]">
          <div className="rounded-control bg-[var(--chart-hover)] p-3">
            <dt className="text-sm text-muted-foreground">Dinero recuperable al año</dt>
            <dd><MontoSoles monto={site.recuperable_anio} className="text-success-text" /></dd>
          </div>
          <div>
            <dt className="text-sm text-muted-foreground">Gasto mensual promedio</dt>
            <dd><MontoSoles monto={site.gasto_mensual_promedio} textoSinMonto="Gasto aún no disponible" className={site.gasto_mensual_promedio === null ? undefined : 'text-xl'} /></dd>
          </div>
          <div className="flex flex-wrap items-baseline gap-2">
            <dt className="text-sm text-muted-foreground">Fallas detectadas</dt>
            <dd className="font-semibold tabular-nums">{site.fallas}</dd>
          </div>
        </dl>
      )}

      {site.estado === 'lista' && (
        <div className="mt-auto border-t border-border pt-3">
          <Link to={`/sedes/${site.id}`} aria-label={`Ver análisis de ${site.nombre}`} className="inline-flex items-center gap-2 rounded-control px-2 py-1 font-semibold text-primary underline underline-offset-4 hover:bg-muted hover:text-foreground">
            Ver análisis
            <ArrowRight aria-hidden="true" className="size-4 shrink-0" />
          </Link>
        </div>
      )}
    </Tarjeta>
  )
}
