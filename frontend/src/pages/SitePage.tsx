import { useQuery } from '@tanstack/react-query'
import { lazy, Suspense, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, ApiError } from '@/api'
import { ChatPanel } from '@/components/ChatPanel'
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
  const [relatedId, setRelatedId] = useState<number>()
  const site = useQuery({
    queryKey: ['sede', siteId],
    queryFn: () => api.obtenerSede(siteId),
    enabled: validId,
    retry: false,
    retryOnMount: false,
    refetchInterval: (query) => query.state.data?.estado === 'procesando' ? 1500 : false,
  })
  const period = site.data?.periodo

  useEffect(() => {
    if (relatedId === undefined) return
    const id = section.id === 'acciones' ? 'related-actions' : `case-${relatedId}`
    const focusTarget = () => {
      const target = document.getElementById(id)
      if (!target) return
      target.focus()
      observer.disconnect()
    }
    const observer = new MutationObserver(focusTarget)
    observer.observe(document.getElementById('site-section')?.parentElement ?? document.body, { childList: true, subtree: true })
    focusTarget()
    return () => observer.disconnect()
  }, [relatedId, section.id])

  return (
    <>
      <Link to="/" className="underline">Volver a Mis sedes</Link>
      <h1 className="mt-4 break-words font-semibold">{site.data?.nombre ?? 'Detalle de sede'}</h1>
      {period && <p className="mt-1 text-muted-foreground">De {formatMonth(period.desde, true)} a {formatMonth(period.hasta, true)}</p>}
      {import.meta.env.VITE_USE_MOCK === 'true' && <p className="mt-1 text-sm text-muted-foreground">Datos de demostración</p>}
      <div className="mt-6 grid min-w-0 gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        {validId && <ChatPanel key={siteId} siteId={siteId} siteName={site.data?.nombre} state={site.data?.estado} unavailable={site.isError} />}
        <section aria-labelledby="site-section" className="min-w-0 lg:col-start-1 lg:row-start-1">
          <div role="group" aria-label="Secciones de la sede" className="flex flex-wrap gap-2 border-b border-border pb-3">
            {sections.map((item) => (
              <button
                key={item.id}
                type="button"
                aria-pressed={section.id === item.id}
                onClick={() => { setRelatedId(undefined); setSection(item) }}
                className="cursor-pointer rounded-md px-3 py-2 hover:bg-muted aria-pressed:bg-primary aria-pressed:font-semibold aria-pressed:text-primary-foreground"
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
                    {section.id === 'plata' && <GastoSede siteId={siteId} onActions={(findingId) => { setRelatedId(findingId); setSection(sections[2]) }} />}
                    {section.id === 'fallas' && <FallasSede siteId={siteId} onActions={(findingId) => { setRelatedId(findingId); setSection(sections[2]) }} />}
                    {section.id === 'acciones' && <AccionesSede siteId={siteId} relatedId={relatedId} onCase={(findingId) => { setRelatedId(findingId); setSection(sections[1]) }} onMoneyCase={(findingId) => { setRelatedId(findingId); setSection(sections[0]) }} />}
                  </Suspense>
                )}
              </>
            )}
          </div>
        </section>
      </div>
    </>
  )
}
