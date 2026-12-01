import { useQuery } from '@tanstack/react-query'
import { CalendarDays, CircleAlert, Clock, ReceiptText, UserRound } from 'lucide-react'
import { api, ApiError } from '@/api'
import { EstadoCarga } from '@/components/EstadoCarga'
import { EstadoError } from '@/components/EstadoError'
import { EstadoVacio } from '@/components/EstadoVacio'
import { MontoSoles } from '@/components/MontoSoles'
import { Tarjeta } from '@/components/Tarjeta'
import type { Accion } from '@/types/api'

const urgencyGroups = [
  { id: 'ya', label: 'Ya', icon: CircleAlert, tone: 'text-critical-text' },
  { id: 'este_mes', label: 'Este mes', icon: Clock, tone: 'text-warning-text' },
  { id: 'planificar', label: 'Planificar', icon: CalendarDays, tone: 'text-primary' },
] as const

function AccionItem({ action, group }: { action: Accion; group: (typeof urgencyGroups)[number] }) {
  return (
    <Tarjeta className="space-y-3">
      <header className="space-y-2">
        <p className={`inline-flex items-center gap-2 text-sm font-semibold ${group.tone}`}>
          <group.icon aria-hidden="true" className="size-4 shrink-0" />{group.label}
        </p>
        <h4 className="wrap-anywhere font-heading font-semibold">{action.que_hacer ?? 'Acción aún no disponible'}</h4>
      </header>
      <dl className="space-y-3 border-t border-border pt-3">
        <div>
          <dt className="text-sm text-muted-foreground">Ahorro potencial al año</dt>
          <dd><MontoSoles monto={action.ahorro_soles_anio} textoSinMonto="Ahorro por estimar" className={action.ahorro_soles_anio === null ? undefined : 'text-success-text'} /></dd>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="min-w-0">
            <dt className="flex items-center gap-2 text-sm text-muted-foreground"><UserRound aria-hidden="true" className="size-4 shrink-0" />Quién lo hace</dt>
            <dd className="mt-1 wrap-anywhere font-medium">{action.quien ?? 'Responsable por definir'}</dd>
          </div>
          <div className="min-w-0">
            <dt className="flex items-center gap-2 text-sm text-muted-foreground"><ReceiptText aria-hidden="true" className="size-4 shrink-0" />Costo de implementación</dt>
            <dd className="mt-1 wrap-anywhere font-medium">{action.costo ?? 'Por cotizar'}</dd>
          </div>
        </div>
      </dl>
    </Tarjeta>
  )
}

export default function AccionesSede({ siteId }: { siteId: number }) {
  const actions = useQuery({
    queryKey: ['sede', siteId, 'acciones'],
    queryFn: () => api.obtenerAcciones(siteId),
    retry: false,
    retryOnMount: false,
  })
  const data = actions.data

  return (
    <>
      <EstadoCarga activo={actions.isPending || (actions.isFetching && !actions.data)} mensaje="Cargando las acciones de la sede…" />
      {actions.isError && !actions.isFetching && (
        <Tarjeta>
          <EstadoError mensaje={actions.error instanceof ApiError ? actions.error.message : 'No pudimos cargar las acciones.'} onReintentar={() => void actions.refetch()} />
        </Tarjeta>
      )}
      {data?.length === 0 && (
        <Tarjeta><EstadoVacio titulo="Todavía no hay acciones recomendadas" descripcion="El análisis no generó recomendaciones con los datos disponibles para esta sede." /></Tarjeta>
      )}
      {data && data.length > 0 && (
        <div className="space-y-6">
          <p className="text-sm text-muted-foreground">Empieza por las acciones más urgentes. Los ahorros son estimados.</p>
          {urgencyGroups.map((group) => {
            const items = data.filter((action) => action.urgencia === group.id)
            if (!items.length) return null
            return (
              <section key={group.id} aria-labelledby={`actions-${group.id}`} className="space-y-3">
                <h3 id={`actions-${group.id}`} className={`font-heading text-lg font-semibold ${group.tone}`}>{group.label}</h3>
                <ul className="space-y-3">
                  {items.map((action) => <li key={action.id}><AccionItem action={action} group={group} /></li>)}
                </ul>
              </section>
            )
          })}
        </div>
      )}
    </>
  )
}
