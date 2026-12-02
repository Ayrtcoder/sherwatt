import { useQuery } from '@tanstack/react-query'
import { CalendarDays, CircleAlert, Clock, ReceiptText, UserRound } from 'lucide-react'
import { ComparacionCaso, ComparacionEvidencia } from '@/components/ComparacionCaso'
import { EvidenciaModal } from '@/components/EvidenciaModal'
import { evidenceQuery } from '@/lib/evidenceQuery'
import { findingCategory } from '@/lib/findingCategory'
import { api, ApiError } from '@/api'
import { EstadoCarga } from '@/components/EstadoCarga'
import { EstadoError } from '@/components/EstadoError'
import { EstadoVacio } from '@/components/EstadoVacio'
import { MontoSoles } from '@/components/MontoSoles'
import { Tarjeta } from '@/components/Tarjeta'
import type { Accion, Hallazgo } from '@/types/api'

const urgencyGroups = [
  { id: 'ya', label: 'Ya', icon: CircleAlert, tone: 'text-critical-text' },
  { id: 'este_mes', label: 'Este mes', icon: Clock, tone: 'text-warning-text' },
  { id: 'planificar', label: 'Planificar', icon: CalendarDays, tone: 'text-primary' },
] as const

function AccionItem({ action, finding, openCase, siteId, related }: {
  action: Accion
  finding?: Hallazgo
  openCase?: () => void
  siteId: number
  related: boolean
}) {
  const extraEvidence = useQuery({ ...evidenceQuery(siteId, action.hallazgo_id), enabled: !finding })
  const inferredCategory = extraEvidence.data?.tipo === 'plano' ? 'plano_vs_real' :
    extraEvidence.data?.tipo === 'recibo' ? 'cobro_vad' : undefined
  const category = findingCategory(finding?.detector ?? inferredCategory)
  const recommendation = action.que_hacer ?? 'Acción aún no disponible'
  const title = [...new Intl.Segmenter('es', { granularity: 'sentence' }).segment(recommendation)][0]?.segment.trim() || recommendation
  return (
    <Tarjeta className={`space-y-4 p-5 ${related ? "ring-2 ring-ring" : ""}`}>
      <header className="space-y-2">
        <p className="flex items-center gap-2 text-sm font-semibold text-muted-foreground">
          <span className="icon-tile"><category.icon aria-hidden="true" className="size-4" /></span>{category.action}
        </p>
        <h4 className="wrap-anywhere font-heading font-semibold">{title}</h4>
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
      {finding?.evidencia_url && <ComparacionCaso siteId={siteId} findingId={finding.id} detector={finding.detector} />}
      {!finding && extraEvidence.data && <ComparacionEvidencia evidence={extraEvidence.data} />}
      {title !== recommendation && <details className="disclosure"><summary>Ver recomendación completa</summary><p className="mt-2 wrap-anywhere">{recommendation}</p></details>}
      {openCase ? <button type="button" className="rounded-control px-3 py-2 font-semibold text-primary hover:bg-[var(--chart-hover)]" onClick={openCase}>Ver caso relacionado</button> :
        <EvidenciaModal siteId={siteId} findingId={action.hallazgo_id} title={finding?.titulo ?? title} finding={finding} label="Ver pistas del caso relacionado" />}
    </Tarjeta>
  )
}

export default function AccionesSede({ siteId, relatedId, onCase, onMoneyCase }: { siteId: number; relatedId?: number; onCase?: (id: number) => void; onMoneyCase?: (id: number) => void }) {
  const actions = useQuery({
    queryKey: ['sede', siteId, 'acciones'],
    queryFn: () => api.obtenerAcciones(siteId),
    retry: false,
    retryOnMount: false,
  })
  const sites = useQuery({ queryKey: ['sedes'], queryFn: () => api.listarSedes(), enabled: Boolean(onCase), retry: false })
  const cases = useQuery({ queryKey: ['sede', siteId, 'fallas'], queryFn: () => api.obtenerFallas(siteId), enabled: Boolean(onCase), retry: false, retryOnMount: false })
  const money = useQuery({ queryKey: ['sede', siteId, 'plata'], queryFn: () => api.obtenerPlata(siteId), enabled: Boolean(onMoneyCase), retry: false, retryOnMount: false })
  const recoverable = sites.data?.find((site) => site.id === siteId)?.recuperable_anio
  const data = actions.data
  const linked = data?.filter((action) => action.hallazgo_id === relatedId)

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
          {recoverable != null && <Tarjeta className="bg-[var(--chart-hover)] p-5">
            <h3 className="font-heading font-semibold">Dinero recuperable al año</h3>
            <MontoSoles monto={recoverable} className="text-success-text sm:text-4xl" />
          </Tarjeta>}
          {Boolean(linked?.length) && <div id="related-actions" tabIndex={-1} className="rounded-control bg-[var(--chart-hover)] p-3 text-sm">
            <p className="font-semibold">Acciones del caso seleccionado</p>
            <ul className="mt-1 flex flex-wrap gap-3">{linked?.map((action) => (
              <li key={action.id}><a className="font-semibold text-primary underline" href={`#action-${action.id}`} onClick={(event) => {
                event.preventDefault()
                document.getElementById(`action-${action.id}`)?.focus()
              }}>{action.que_hacer ?? 'Acción recomendada'}</a></li>
            ))}</ul>
          </div>}
          <p className="text-sm text-muted-foreground">Empieza por las acciones más urgentes. Los ahorros son estimados.</p>
          {urgencyGroups.map((group) => {
            const items = data.filter((action) => action.urgencia === group.id)
            if (!items.length) return null
            return (
              <section key={group.id} aria-labelledby={`actions-${group.id}`} className="space-y-3">
                <h3 id={`actions-${group.id}`} className={`flex items-center gap-2 font-heading text-lg font-bold ${group.tone}`}><group.icon aria-hidden="true" className="size-5" />{group.label}</h3>
                <ul className="space-y-3">
                  {items.map((action) => {
                    const caseFinding = cases.data?.find((finding) => finding.id === action.hallazgo_id)
                    const moneyFinding = money.data?.hallazgos.find((finding) => finding.id === action.hallazgo_id)
                    const open = caseFinding ? onCase : moneyFinding ? onMoneyCase : undefined
                    return <li key={action.id} id={`action-${action.id}`} tabIndex={-1}>
                      <AccionItem siteId={siteId} action={action} finding={caseFinding ?? moneyFinding} related={action.hallazgo_id === relatedId} openCase={open && (() => open(action.hallazgo_id))} />
                    </li>
                  })}
                </ul>
              </section>
            )
          })}
        </div>
      )}
    </>
  )
}
