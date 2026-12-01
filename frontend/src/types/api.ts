export type EstadoSede = 'procesando' | 'lista' | 'error'
export type EtapaSede = 'consumo' | 'plano' | 'recibos' | 'analisis' | 'textos' | 'listo'
export type CertezaHallazgo = 'confirmado' | 'probable'
export type CertezaPlano = 'confirmado' | 'a_confirmar'
export type TipoElemento = 'transformador' | 'tablero' | 'equipo' | 'banco_condensadores'
export type Urgencia = 'ya' | 'este_mes' | 'planificar'

export type Salud = { estado: 'ok' }
export type ErrorRespuesta = { error: string }
export type Periodo = { desde: string; hasta: string }

export interface SedeResumen {
  id: number
  nombre: string
  estado: EstadoSede
  gasto_mensual_promedio: number | null
  recuperable_anio: number
  fallas: number
}

export interface SedeDetalle {
  id: number
  nombre: string
  estado: EstadoSede
  etapa: EtapaSede
  error: string | null
  periodo: Periodo | null
  tipo_cambio: number
}

export interface CrearSedePedido {
  nombre: string
  consumo: File
  plano: File[]
  recibos: File[]
}

export type SedeCreada = Pick<SedeDetalle, 'id' | 'estado' | 'etapa'>

export interface Hallazgo {
  id: number
  detector: string
  titulo: string | null
  explicacion: string | null
  soles_mes: number | null
  certeza: CertezaHallazgo
  nota_certeza: string | null
  evidencia_url: string
}

export interface Accion {
  id: number
  hallazgo_id: number
  que_hacer: string | null
  quien: string | null
  costo: string | null
  ahorro_soles_anio: number | null
  urgencia: Urgencia
}

export interface GastoArea {
  area: string
  tablero: string | null
  soles_mes: number
  porcentaje: number
}

export interface GastoMes {
  mes: string
  electricidad: number
  demanda: number
  multas: number
  otros: number
  total: number
}

export interface Plata {
  total_periodo: number
  promedio_mensual: number
  por_area: GastoArea[]
  por_mes: GastoMes[]
  hallazgos: Hallazgo[]
  es_estimado: boolean
}

export type Punto = { x: string; y: number | null }
export type Serie = { nombre: string; puntos: Punto[] }
export type LineaRecibo = { mes: string; concepto: string; monto_soles: number }
export type ElementoEvidencia = {
  elemento: string
  valor_diseno: number
  valor_medido: number | null
  unidad: string
}

type EvidenciaBase = { titulo: string; fuente: string }
type DatosGrafico = { unidad: string; series: Serie[] }

export type Evidencia = EvidenciaBase & (
  | ({ tipo: 'serie' } & DatosGrafico)
  | ({ tipo: 'barras' } & DatosGrafico)
  | { tipo: 'recibo'; lineas: LineaRecibo[] }
  | { tipo: 'plano'; elementos: ElementoEvidencia[] }
)

export interface ElementoArbol {
  id: string
  nombre: string
  tipo: TipoElemento
  padre: string | null
  potencia_diseno_kw: number | null
  capacidad_kva: number | null
  capacidad_kvar: number | null
  certeza: CertezaPlano
}

export type Plano = { elementos: ElementoArbol[] }
export type MensajeChat = { rol: 'usuario' | 'asistente'; texto: string }
export type ChatPedido = { mensaje: string; historial: MensajeChat[] }
export type ChatRespuesta = { respuesta: string; fuentes: string[] }
