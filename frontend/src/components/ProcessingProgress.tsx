import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, Circle, CircleAlert, LoaderCircle } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, ApiError } from '@/api'
import { EstadoError } from '@/components/EstadoError'
import { Tarjeta } from '@/components/Tarjeta'
import type { EtapaSede, SedeCreada } from '@/types/api'

const stages: ReadonlyArray<{ id: EtapaSede; label: string }> = [
  { id: 'consumo', label: 'Revisando tu historial de consumo' },
  { id: 'plano', label: 'Identificando tus equipos eléctricos' },
  { id: 'recibos', label: 'Revisando tus recibos' },
  { id: 'analisis', label: 'Investigando problemas energéticos' },
  { id: 'textos', label: 'Preparando tus recomendaciones' },
  { id: 'listo', label: 'Investigación completada' },
]

export function ProcessingProgress({ created }: { created: SedeCreada }) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const heading = useRef<HTMLHeadingElement>(null)
  const site = useQuery({
    queryKey: ['sede', created.id],
    queryFn: () => api.obtenerSede(created.id),
    retry: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    refetchInterval: ({ state }) =>
      state.status === 'success' && state.data?.estado === 'procesando' ? 1500 : false,
  })
  const state = site.data?.estado ?? created.estado
  const step = state === 'lista' ? stages.length - 1 :
    stages.findIndex(({ id }) => id === (site.data?.etapa ?? created.etapa))
  const trackingError = site.isError && !site.isFetching

  useEffect(() => { heading.current?.focus() }, [])
  useEffect(() => {
    if (state === 'procesando') return
    void queryClient.invalidateQueries({ queryKey: ['sedes'] })
    if (state === 'lista') void navigate(`/sedes/${created.id}`, { replace: true })
  }, [state, queryClient, navigate, created.id])

  return (
    <>
      <header className="space-y-2 rounded-panel bg-foreground p-5 text-card sm:p-8">
        <h1 ref={heading} tabIndex={-1} id="new-site-title" className="font-bold">Estamos investigando tu sede</h1>
        <p>Recibimos tus documentos. Puedes volver a Mis sedes mientras avanza la investigación.</p>
      </header>
      <Tarjeta className="max-w-2xl space-y-4 sm:p-6">
        <h2 className="font-bold">Avance de la investigación</h2>
        <p role="status" className="sr-only">
          {state === 'procesando' && !trackingError ? stages[step]?.label : state === 'lista' ? 'Investigación completada' : ''}
        </p>
        <ol className="grid gap-2 sm:grid-cols-2">
          {stages.map(({ id, label }, index) => {
            const current = step === index && state !== 'lista'
            const complete = index < step || state === 'lista'
            const failed = current && state === 'error'
            const Icon = failed ? CircleAlert : complete ? Check : current && !trackingError ? LoaderCircle : Circle
            const status = failed ? 'Con error' : complete ? 'Completada' :
              current ? trackingError ? 'Última etapa conocida' : 'En curso' : 'Pendiente'

            return (
              <li key={id} aria-current={current ? 'step' : undefined} className={`flex items-start gap-3 rounded-control p-3 ${current ? 'bg-[var(--chart-hover)] ring-1 ring-ring' : 'bg-background'}`}>
                <Icon aria-hidden="true" className={`mt-0.5 size-5 shrink-0 ${failed ? 'text-critical-text' : complete ? 'text-success-text' : current && !trackingError ? 'text-primary motion-safe:animate-spin' : 'text-muted-foreground'}`} />
                <div>
                  <p className={current ? 'font-bold' : 'font-medium'}>{label}</p>
                  <p className="text-sm text-muted-foreground">{status}</p>
                </div>
              </li>
            )
          })}
        </ol>
        {state === 'error' && (
          <div role="alert">
            <EstadoError mensaje={site.data?.error ?? 'No pudimos completar la investigación de esta sede.'} />
          </div>
        )}
        {trackingError && state === 'procesando' && (
          <div role="alert">
            <EstadoError
              mensaje={site.error instanceof ApiError ? site.error.message : 'No pudimos consultar el avance.'}
              onReintentar={site.error instanceof ApiError && site.error.status === 404 ? undefined : () => void site.refetch()}
            />
          </div>
        )}
      </Tarjeta>
    </>
  )
}
