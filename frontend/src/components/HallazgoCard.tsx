import { ArrowRight } from 'lucide-react'
import { ComparacionCaso } from '@/components/ComparacionCaso'
import { findingCategory } from '@/lib/findingCategory'
import { EtiquetaCerteza } from '@/components/EtiquetaCerteza'
import { EvidenciaModal } from '@/components/EvidenciaModal'
import { MontoSoles } from '@/components/MontoSoles'
import { Tarjeta } from '@/components/Tarjeta'
import type { Accion, Hallazgo } from '@/types/api'

const casesWithoutDirectCost = new Set(['equipo_apagado', 'limite_contrato', 'factor_potencia'])

export function HallazgoCard({ siteId, finding, related, onActions }: { siteId: number; finding: Hallazgo; related?: Accion[]; onActions?: (id: number) => void }) {
  const category = findingCategory(finding.detector)
  const title = finding.titulo ?? 'Caso sin título disponible'
  const potentialSaving = finding.detector === 'noches_anomalas'

  return (
    <Tarjeta className="space-y-4 p-5" aria-labelledby={`finding-${finding.id}-title`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="inline-flex items-center gap-2 text-sm font-medium text-muted-foreground"><span className="icon-tile"><category.icon aria-hidden="true" className="size-4" /></span>{category.label}</span>
        <EtiquetaCerteza certeza={finding.certeza} />
      </div>
      <h3 id={`finding-${finding.id}-title`} className="wrap-anywhere font-heading text-lg font-semibold">{title}</h3>
      <div>
        {finding.soles_mes !== null && <p className="text-sm text-muted-foreground">{potentialSaving ? 'Ahorro posible al mes' : 'Impacto económico mensual'}</p>}
        <MontoSoles monto={finding.soles_mes} textoSinMonto={casesWithoutDirectCost.has(finding.detector) ? 'Sin costo directo' : 'Costo directo no informado'} className={finding.soles_mes !== null && !potentialSaving ? 'text-critical-text' : undefined} />
      </div>
      {finding.evidencia_url && <ComparacionCaso siteId={siteId} findingId={finding.id} detector={finding.detector} />}
      {related?.[0]?.que_hacer && <p className="text-sm"><strong>Punto de intervención</strong><br />{related[0].que_hacer}</p>}
      <details className="disclosure">
        <summary>Explorar explicación y certeza</summary>
        <p className="mt-2">{finding.explicacion ?? 'La explicación de este caso aún no está disponible.'}</p>
        {finding.nota_certeza && <p className="mt-2 text-muted-foreground">{finding.nota_certeza}</p>}
      </details>
      <div className="flex flex-wrap gap-2">
        {finding.evidencia_url && <EvidenciaModal siteId={siteId} findingId={finding.id} title={title} finding={finding} />}
        {onActions && Boolean(related?.length) && <button type="button" className="inline-flex items-center gap-2 rounded-control px-3 py-2 font-semibold text-primary hover:bg-[var(--chart-hover)]" onClick={() => onActions(finding.id)}>
          {related?.length === 1 ? 'Ver acción' : 'Ver acciones relacionadas'} <ArrowRight aria-hidden="true" className="size-4" />
        </button>}
      </div>
    </Tarjeta>
  )
}
