import { useQuery } from '@tanstack/react-query'
import { lazy, Suspense, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, ApiError } from '@/api'
import { EstadoCarga } from '@/components/EstadoCarga'
import { EstadoError } from '@/components/EstadoError'
import { Tarjeta } from '@/components/Tarjeta'
import { formatMonth } from '@/lib/formatMonth'

const GastoSede = lazy(() => import('@/components/GastoSede'))
const FallasSede = lazy(() => import('@/components/FallasSede'))
const AccionesSede = lazy(() => import('@/components/AccionesSede'))

const sections = [
  { id: 'plata', title: '¿En qué se va tu plata?', component: GastoSede, loading: 'Cargando el gasto de la sede…', processing: 'Sus gastos aparecerán cuando termine el análisis.' },
  { id: 'fallas', title: 'Lo que está fallando', component: FallasSede, loading: 'Cargando los casos de la sede…', processing: 'Los casos aparecerán cuando termine el análisis.' },
  { id: 'acciones', title: 'Qué hacer', component: AccionesSede, loading: 'Cargando las acciones de la sede…', processing: 'Las acciones aparecerán cuando termine el análisis.' },
] as const

export function SitePage() {
  const { id } = useParams()
  const siteId = Number(id)
  const validId = /^\d+$/.test(id ?? '') && Number.isSafeInteger(siteId) && siteId > 0
  const [section, setSection] = useState<(typeof sections)[number]>(sections[0])
  const site = useQuery({
    queryKey: ['sede', siteId],
    queryFn: () => api.obtenerSede(siteId),
    enabled: validId,
    retry: false,
    retryOnMount: false,
    refetchInterval: (query) => query.state.data?.estado === 'procesando' ? 1500 : false,
  })
  const period = site.data?.periodo
  const Panel = section.component

  return (
    <>
      <Link to="/" className="underline">Volver a Mis sedes</Link>
      <h1 className="mt-4 break-words font-semibold">{site.data?.nombre ?? 'Detalle de sede'}</h1>
      {period && <p className="mt-1 text-muted-foreground">De {formatMonth(period.desde, true)} a {formatMonth(period.hasta, true)}</p>}
      {import.meta.env.VITE_USE_MOCK === 'true' && <p className="mt-1 text-sm text-muted-foreground">Datos de demostración</p>}
      <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,1fr)_16rem]">
        <section aria-labelledby="site-section" className="min-w-0">
          <div role="group" aria-label="Secciones de la sede" className="flex flex-wrap gap-2 border-b border-border pb-3">
            {sections.map((item) => (
              <button
                key={item.id}
                type="button"
                aria-pressed={section.id === item.id}
                onClick={() => setSection(item)}
                className="cursor-pointer rounded-md px-3 py-2 hover:bg-muted aria-pressed:bg-muted aria-pressed:font-semibold"
              >
                {item.title}
              </button>
            ))}
          </div>
          <h2 id="site-section" className="mt-5 text-xl font-semibold">{section.title}</h2>
          <div className="mt-4 space-y-4">
            {!validId ? <Tarjeta><EstadoError mensaje="No encontramos esa sede." /></Tarjeta> : (
              <>
                <EstadoCarga activo={site.isPending || (site.isFetching && !site.data)} mensaje="Cargando la sede…" />
                {site.isError && !site.isFetching && (
                  <Tarjeta><EstadoError mensaje={site.error instanceof ApiError ? site.error.message : 'No pudimos cargar esta sede.'} onReintentar={() => void site.refetch()} /></Tarjeta>
                )}
                {site.data?.estado === 'procesando' && (
                  <Tarjeta><EstadoCarga mensaje={`Estamos procesando esta sede. ${section.processing}`} /></Tarjeta>
                )}
                {site.data?.estado === 'error' && (
                  <Tarjeta><EstadoError mensaje={site.data.error ?? 'No pudimos completar el análisis de esta sede.'} /></Tarjeta>
                )}
                {site.data?.estado === 'lista' && (
                  <Suspense fallback={<EstadoCarga mensaje={section.loading} />}>
                    <Panel siteId={siteId} />
                  </Suspense>
                )}
              </>
            )}
          </div>
        </section>
        <aside aria-labelledby="chat-title" className="rounded-md border border-border p-4 lg:sticky lg:top-4 lg:self-start">
          <h2 id="chat-title" className="text-xl font-semibold">Chat de la sede</h2>
          <p className="mt-2 text-muted-foreground">Aquí podrás hacer preguntas sobre la sede.</p>
        </aside>
      </div>
    </>
  )
}
