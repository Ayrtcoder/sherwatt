import { ApiError, type ApiClient } from './client'

export function createHttpClient(baseUrl: string, transport: typeof fetch = fetch): ApiClient {
  const base = baseUrl.replace(/\/+$/, '')

  async function request<T>(path: string, options?: RequestInit): Promise<T> {
    let response: Response
    try {
      response = await transport(`${base}${path}`, options)
    } catch {
      throw new ApiError('No pudimos conectar con Sherwatt. Revisa tu conexión e intenta de nuevo.')
    }

    let body: unknown
    try {
      body = await response.json()
    } catch {
      if (response.ok) {
        throw new ApiError('Sherwatt devolvió una respuesta que no pudimos leer.', response.status)
      }
    }

    if (!response.ok) {
      const message = typeof body === 'object' && body !== null && 'error' in body &&
        typeof body.error === 'string' ? body.error.trim() : ''
      throw new ApiError(message || 'No pudimos completar la solicitud.', response.status)
    }

    return body as T
  }

  return {
    health: () => request('/health'),
    listarSedes: () => request('/sedes'),
    obtenerSede: (id) => request(`/sedes/${id}`),
    crearSede: ({ nombre, consumo, plano, recibos }) => {
      const body = new FormData()
      body.append('nombre', nombre)
      body.append('consumo', consumo)
      for (const file of plano) body.append('plano', file)
      for (const file of recibos) body.append('recibos', file)
      return request('/sedes', { method: 'POST', body })
    },
    obtenerPlata: (id) => request(`/sedes/${id}/plata`),
    obtenerFallas: (id) => request(`/sedes/${id}/fallas`),
    obtenerAcciones: (id) => request(`/sedes/${id}/acciones`),
    obtenerEvidencia: (id, hallazgoId) => request(`/sedes/${id}/evidencia/${hallazgoId}`),
    obtenerPlano: (id) => request(`/sedes/${id}/plano`),
    enviarChat: (id, pedido) => request(`/sedes/${id}/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pedido),
    }),
  }
}
