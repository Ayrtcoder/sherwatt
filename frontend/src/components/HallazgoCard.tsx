import { FolderSearch } from 'lucide-react'
import { EtiquetaCerteza } from '@/components/EtiquetaCerteza'
import { EvidenciaModal } from '@/components/EvidenciaModal'
import { MontoSoles } from '@/components/MontoSoles'
import { Tarjeta } from '@/components/Tarjeta'
import type { Hallazgo } from '@/types/api'

const casesWithoutDirectCost = new Set(['equipo_apagado', 'limite_contrato', 'factor_potencia'])

export function HallazgoCard({ siteId, finding }: { siteId: number; finding: Hallazgo }) {
  const title = finding.titulo ?? 'Caso sin título disponible'
  const potentialSaving = finding.detector === 'noches_anomalas'

  return (
    <Tarjeta className="space-y-4" aria-labelledby={`finding-${finding.id}-title`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="inline-flex items-center gap-2 text-sm font-medium text-muted-foreground"><FolderSearch aria-hidden="true" className="size-4" />Caso</span>
        <EtiquetaCerteza certeza={finding.certeza} />
      </div>
      <h3 id={`finding-${finding.id}-title`} className="wrap-anywhere font-heading text-lg font-semibold">{title}</h3>
      <div>
        {finding.soles_mes !== null && <p className="text-sm text-muted-foreground">{potentialSaving ? 'Ahorro posible al mes' : 'Impacto económico mensual'}</p>}
        <MontoSoles monto={finding.soles_mes} textoSinMonto={casesWithoutDirectCost.has(finding.detector) ? 'Sin costo directo' : 'Costo directo no informado'} className={finding.soles_mes !== null && !potentialSaving ? 'text-critical-text' : undefined} />
      </div>
      <p>{finding.explicacion ?? 'La explicación de este caso aún no está disponible.'}</p>
      {finding.nota_certeza && <p className="border-l-2 border-border pl-3 text-sm text-muted-foreground">{finding.nota_certeza}</p>}
      {finding.evidencia_url && <EvidenciaModal siteId={siteId} findingId={finding.id} title={title} finding={finding} />}
    </Tarjeta>
  )
}
