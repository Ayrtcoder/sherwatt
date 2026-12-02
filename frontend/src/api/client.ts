import type {
  Accion, ChatPedido, ChatRespuesta, CrearSedePedido, Evidencia, Hallazgo,
  Plano, Plata, Salud, SedeCreada, SedeDetalle, SedeResumen,
} from '@/types/api'

export interface ApiClient {
  health(): Promise<Salud>
  listarSedes(): Promise<SedeResumen[]>
  obtenerSede(id: number): Promise<SedeDetalle>
  crearSede(pedido: CrearSedePedido): Promise<SedeCreada>
  obtenerPlata(id: number): Promise<Plata>
  obtenerFallas(id: number): Promise<Hallazgo[]>
  obtenerAcciones(id: number): Promise<Accion[]>
  obtenerEvidencia(id: number, hallazgoId: number): Promise<Evidencia>
  obtenerPlano(id: number): Promise<Plano>
  enviarChat(id: number, pedido: ChatPedido): Promise<ChatRespuesta>
}

export class ApiError extends Error {
  readonly status: number | null

  constructor(message: string, status: number | null = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}
