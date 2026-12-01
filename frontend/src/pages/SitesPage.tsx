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
      <header className="flex flex-wrap items-center justify-between gap-4 rounded-panel border border-border bg-[color-mix(in_srgb,var(--smart-mint)_24%,var(--background))] p-4 sm:p-6">
        <div className="space-y-2">
          <h1 id="sites-title" className="font-bold">Mis sedes</h1>
          <p>Consulta cuánto gasta cada sede y cuánto podrías recuperar.</p>
        </div>
        <Link to="/sedes/nueva" className="inline-flex items-center gap-2 rounded-control bg-primary px-4 py-2 font-medium text-primary-foreground">
          <Plus aria-hidden="true" className="size-5 shrink-0" />
          Agregar sede
        </Link>
      </header>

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

      {sites.data && sites.data.length > 0 && (
        <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" aria-label="Sedes">
          {sites.data.map((site) => <li key={site.id} className="min-w-0"><SedeCard site={site} /></li>)}
        </ul>
      )}
    </section>
  )
}
