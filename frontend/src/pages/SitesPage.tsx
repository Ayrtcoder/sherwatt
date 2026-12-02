import { useQuery } from '@tanstack/react-query'
import { Plus } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api, ApiError } from '@/api'
import { EstadoCarga } from '@/components/EstadoCarga'
import { EstadoError } from '@/components/EstadoError'
import { EstadoVacio } from '@/components/EstadoVacio'
import { SedeCard } from '@/components/SedeCard'
import { Tarjeta } from '@/components/Tarjeta'

export function SitesPage() {
  const sites = useQuery({
    queryKey: ['sedes'],
    queryFn: () => api.listarSedes(),
    retry: false,
    retryOnMount: false,
    refetchInterval: (query) => query.state.data?.some(({ estado }) => estado === 'procesando') ? 1500 : false,
  })

  return (
    <section aria-labelledby="sites-title" className="space-y-6">
      <header className="grid items-center gap-6 overflow-hidden rounded-panel bg-foreground px-5 py-6 text-card sm:grid-cols-[1.4fr_1fr] sm:px-10 sm:py-8">
        <div className="space-y-4">
          <p className="text-sm font-semibold text-[var(--smart-mint)]">Descubre. Investiga. Actúa.</p>
          <h1 id="sites-title" className="max-w-[12ch] text-4xl leading-tight font-extrabold sm:text-6xl">Cada watt cuenta.</h1>
          <p className="max-w-md">Sherwatt, tu detective energético, te ayuda a descubrir dónde se va tu plata y qué puedes hacer para ahorrar.</p>
        </div>
        <svg className="mx-auto hidden w-full max-w-xs sm:block" viewBox="0 0 300 190" fill="none" aria-hidden="true">
          <g stroke="var(--energy-cyan)" opacity=".35" strokeWidth="1">
            <path d="M15 48h41l27 27h168m-231 61h40m175-9h44v-27m-43-70h25v43M28 158h248" />
            <circle cx="15" cy="48" r="4" /><circle cx="20" cy="136" r="4" /><circle cx="235" cy="30" r="4" />
          </g>
          <g stroke="var(--smart-mint)" strokeWidth="3" strokeLinejoin="round">
            <path d="M35 157V93h65v64m0-25h19v25m-73 0h97M49 106h12m14 0h12m-38 16h12m14 0h12m-27 35v-19h15v19" />
            <path d="M115 128V62l37-23 36 23v35m-57-20h11m15 0h13m-39 16h11m15 0h13" />
          </g>
          <circle cx="184" cy="110" r="48" fill="var(--deep-petrol)" stroke="var(--smart-mint)" strokeWidth="5" />
          <path d="m218 144 31 31" stroke="var(--smart-mint)" strokeWidth="10" strokeLinecap="round" />
          <path d="m192 77-27 39h18l-7 27 29-39h-19z" fill="var(--energy-cyan)" />
        </svg>
      </header>

      <h2 className="font-bold">Tus establecimientos</h2>
      {import.meta.env.VITE_USE_MOCK === 'true' && <p className="text-sm text-muted-foreground">Datos de demostración</p>}
      <EstadoCarga activo={sites.isPending || (sites.isFetching && !sites.data)} mensaje="Cargando tus sedes…" />

      {sites.isError && !sites.isFetching && (
        <Tarjeta>
          <EstadoError
            mensaje={sites.error instanceof ApiError ? sites.error.message : 'No pudimos cargar tus sedes.'}
            onReintentar={() => void sites.refetch()}
          />
        </Tarjeta>
      )}

      {sites.isSuccess && sites.data.length === 0 && (
        <Tarjeta>
          <EstadoVacio titulo="Todavía no tienes sedes" descripcion="Agrega una sede para empezar a revisar su gasto de electricidad." />
        </Tarjeta>
      )}

      <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" aria-label="Tus establecimientos">
        {sites.data?.map((site) => <li key={site.id} className="min-w-0"><SedeCard site={site} /></li>)}
        <li className="min-w-0">
          <Link to="/sedes/nueva" className="flex h-full min-h-40 flex-col items-center justify-center gap-2 rounded-panel border border-dashed border-border bg-card p-5 text-center hover:border-primary hover:bg-[var(--chart-hover)]">
            <span className="icon-tile"><Plus aria-hidden="true" className="size-6" /></span>
            <span className="font-heading font-bold text-primary">Agregar sede</span>
            <span className="text-sm text-muted-foreground">Sube los documentos de otro establecimiento.</span>
          </Link>
        </li>
      </ul>
    </section>
  )
}
