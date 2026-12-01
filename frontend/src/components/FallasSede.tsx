import { useQuery } from '@tanstack/react-query'
import { api, ApiError } from '@/api'
import { EstadoCarga } from '@/components/EstadoCarga'
import { EstadoError } from '@/components/EstadoError'
import { EstadoVacio } from '@/components/EstadoVacio'
import { HallazgoCard } from '@/components/HallazgoCard'
import { Tarjeta } from '@/components/Tarjeta'

export default function FallasSede({ siteId }: { siteId: number }) {
  const cases = useQuery({
    queryKey: ['sede', siteId, 'fallas'],
    queryFn: () => api.obtenerFallas(siteId),
    retry: false,
    retryOnMount: false,
  })

  return (
    <>
      <EstadoCarga activo={cases.isPending || (cases.isFetching && !cases.data)} mensaje="Cargando los casos de la sede…" />
      {cases.isError && !cases.isFetching && (
        <Tarjeta>
          <EstadoError mensaje={cases.error instanceof ApiError ? cases.error.message : 'No pudimos cargar los casos.'} onReintentar={() => void cases.refetch()} />
        </Tarjeta>
      )}
      {cases.data?.length === 0 && (
        <Tarjeta><EstadoVacio titulo="No se detectaron fallas" descripcion="El análisis no encontró fallas con los datos disponibles para esta sede." /></Tarjeta>
      )}
      {cases.data && cases.data.length > 0 && (
        <ul className="space-y-4" aria-label="Casos de la sede">
          {cases.data.map((finding) => <li key={finding.id}><HallazgoCard siteId={siteId} finding={finding} /></li>)}
        </ul>
      )}
    </>
  )
}
