import { useQuery } from '@tanstack/react-query'
import { Search } from 'lucide-react'
import { ApiError } from '@/api'
import { EstadoCarga } from '@/components/EstadoCarga'
import { EstadoError } from '@/components/EstadoError'
import { EstadoVacio } from '@/components/EstadoVacio'
import { evidenceQuery } from '@/lib/evidenceQuery'
import { EvidenciaContenido } from '@/components/EvidenciaContenido'
import { Dialog, DialogContent, DialogDescription, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import type { Hallazgo } from '@/types/api'

type FindingContext = Pick<Hallazgo, 'detector' | 'explicacion' | 'nota_certeza' | 'certeza'>
type EvidenciaModalProps = { siteId: number; findingId: number; title: string; finding?: FindingContext; label?: string }

export function EvidenciaModal({ siteId, findingId, title, finding, label = "Ver pistas" }: EvidenciaModalProps) {
  return (
    <Dialog>
      <DialogTrigger asChild>
        <button type="button" aria-label={`${label}: ${title}`} className="inline-flex min-h-10 items-center gap-2 rounded-control border border-input px-3 py-2 font-semibold text-primary hover:bg-muted hover:text-foreground">
          <Search aria-hidden="true" className="size-4 shrink-0" />{label}
        </button>
      </DialogTrigger>
      <DialogContent>
        <DialogTitle className="pr-12 font-heading text-xl font-semibold">Pistas del caso</DialogTitle>
        <DialogDescription className="mt-1 wrap-anywhere pr-12 text-sm text-muted-foreground">{title}</DialogDescription>
        <EvidenciaConsulta siteId={siteId} findingId={findingId} finding={finding} />
      </DialogContent>
    </Dialog>
  )
}

export function EvidenciaConsulta({ siteId, findingId, finding }: Omit<EvidenciaModalProps, 'title' | 'label'>) {
  const evidence = useQuery(evidenceQuery(siteId, findingId))
  const error = evidence.error instanceof ApiError ? evidence.error : null

  return (
    <div className="mt-4 space-y-4">
      <EstadoCarga activo={evidence.isPending || (evidence.isFetching && !evidence.data)} mensaje="Cargando las pistas…" />
      {evidence.isError && !evidence.isFetching && (error?.status === 404 ? (
        <EstadoVacio titulo="Pistas no disponibles" descripcion={error.message} />
      ) : (
        <EstadoError mensaje={error?.message ?? 'No pudimos cargar las pistas.'} onReintentar={() => void evidence.refetch()} />
      ))}
      {evidence.data && <EvidenciaContenido evidence={evidence.data} finding={finding} />}
    </div>
  )
}
