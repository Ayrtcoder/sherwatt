import { api } from '@/api'

export function evidenceQuery(siteId: number, findingId: number) {
  return {
    queryKey: ['sede', siteId, 'evidencia', findingId],
    queryFn: () => api.obtenerEvidencia(siteId, findingId),
    retry: false,
    retryOnMount: false,
    staleTime: 60_000,
  }
}
