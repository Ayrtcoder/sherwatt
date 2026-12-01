import type {
  Accion, ChatPedido, ChatRespuesta, EtapaSede, Evidencia, Hallazgo,
  Plata, Plano, Salud, SedeCreada, SedeDetalle, SedeResumen,
} from '@/types/api'
import { ApiError, type ApiClient } from '../client'
import acciones from './acciones.json'
import chatPedido from './chat_pedido.json'
import chatRespuesta from './chat_respuesta.json'
import error from './error.json'
import evidenciaBarras from './evidencia_barras.json'
import evidenciaPlano from './evidencia_plano.json'
import evidenciaSerie from './evidencia_serie.json'
import fallas from './fallas.json'
import health from './health.json'
import plano from './plano.json'
import plata from './plata.json'
import sede from './sede.json'
import sedes from './sedes.json'
import sedeCreada from './sedes_crear.json'

const scenarios = ['normal', 'cargando', 'error', 'vacio', 'procesando'] as const
export type MockScenario = (typeof scenarios)[number]

export function isMockScenario(value: unknown): value is MockScenario {
  return scenarios.some((scenario) => scenario === value)
}

const stages: readonly EtapaSede[] = ['consumo', 'plano', 'recibos', 'analisis', 'textos', 'listo']
const stageDurationMs = 1_500
export const mockChatQuestion = (id: number) => id === sede.id ? chatPedido.mensaje : undefined
const evidences = new Map<number, Evidencia>([
  [6, evidenciaSerie as Evidencia],
  [8, evidenciaBarras as Evidencia],
  [11, evidenciaPlano as Evidencia],
])
const findingIds = new Set<number>([
  ...plata.hallazgos.map(({ id }) => id),
  ...fallas.map(({ id }) => id),
  ...acciones.map(({ hallazgo_id }) => hallazgo_id),
  1, 13, // Existen en la demo, fuera de las listas públicas (ejemplos_api/README.md).
])

export function createMockClient(scenario: MockScenario = 'normal', now = Date.now): ApiClient {
  const demo = sede as SedeDetalle
  const [summary] = sedes as SedeResumen[]
  type MockSite = { nombre: string; startedAt: number | null }
  const sites = new Map<number, MockSite>([[demo.id, {
    nombre: demo.nombre,
    startedAt: null,
  }]])
  let nextId = sedeCreada.id

  async function respond<T>(operation: () => T | Promise<T>): Promise<T> {
    if (scenario === 'cargando') {
      await new Promise<void>((resolve) => setTimeout(resolve, stageDurationMs))
    }
    if (scenario === 'error') throw new ApiError(error.error, 404)
    return structuredClone(await operation())
  }

  function detail(id: number): SedeDetalle {
    const site = sites.get(id)
    if (!site) throw new ApiError('No encontramos esa sede.', 404)
    if (id === demo.id && scenario === 'procesando') site.startedAt ??= now()
    const step = site.startedAt === null ? stages.length - 1 :
      Math.max(0, Math.floor((now() - site.startedAt) / stageDurationMs))
    const etapa = stages[Math.min(step, stages.length - 1)]
    return {
      ...demo,
      id,
      nombre: site.nombre,
      estado: etapa === 'listo' ? 'lista' : 'procesando',
      etapa,
      periodo: etapa === 'listo' ? demo.periodo : null,
    }
  }

  function ready<T>(id: number, operation: () => T | Promise<T>): Promise<T> {
    return respond(() => {
      if (detail(id).estado !== 'lista') {
        throw new ApiError('La sede todavía se está procesando.', 409)
      }
      return operation()
    })
  }

  function findingsFor(id: number, findings: Hallazgo[]): Hallazgo[] {
    return findings.map((finding) => ({
      ...finding,
      evidencia_url: `/api/v1/sedes/${id}/evidencia/${finding.id}`,
    }))
  }

  return {
    health: () => respond(() => health as Salud),
    listarSedes: () => respond(() => Array.from(sites.keys(), (id): SedeResumen => {
      const { nombre, estado } = detail(id)
      const isReady = estado === 'lista'
      return {
        id, nombre, estado,
        gasto_mensual_promedio: isReady ? summary.gasto_mensual_promedio : null,
        recuperable_anio: isReady ? summary.recuperable_anio : 0,
        fallas: isReady && scenario !== 'vacio' ? summary.fallas : 0,
      }
    }).sort((a, b) => b.recuperable_anio - a.recuperable_anio || a.id - b.id)),
    obtenerSede: (id) => respond(() => detail(id)),
    crearSede: ({ nombre }) => respond(() => {
      const id = nextId++
      // La creación simulada recorre las etapas y luego reutiliza la demo aprobada.
      sites.set(id, { nombre: `${nombre} (datos de demo)`, startedAt: now() })
      return { ...sedeCreada, id } as SedeCreada
    }),
    obtenerPlata: (id) => ready(id, () => ({
      ...plata as Plata,
      hallazgos: findingsFor(id, plata.hallazgos as Hallazgo[]),
    })),
    obtenerFallas: (id) => ready(id, () => scenario === 'vacio' ? [] : findingsFor(id, fallas as Hallazgo[])),
    obtenerAcciones: (id) => ready(id, () => acciones as Accion[]),
    obtenerEvidencia: (id, hallazgoId) => ready(id, async () => {
      const evidencia = evidences.get(hallazgoId)
      if (evidencia) return evidencia
      if (findingIds.has(hallazgoId)) {
        // Respuestas de la API local, extraídas con los detectores y una base en memoria.
        const { default: additional } = await import('./evidencias_salaverry.json')
        const evidence = (additional as Partial<Record<number, Evidencia>>)[hallazgoId]
        if (evidence) return evidence
        throw new ApiError('Esta evidencia no está disponible en los datos de demo.', 404)
      }
      throw new ApiError('No encontramos ese hallazgo en esta sede.', 404)
    }),
    obtenerPlano: (id) => ready(id, () => plano as Plano),
    enviarChat: (id, pedido: ChatPedido) => ready(id, (): ChatRespuesta => (
      pedido.mensaje.trim() === mockChatQuestion(id) ? chatRespuesta : {
        respuesta: id === demo.id
          ? `Esta pregunta no tiene una respuesta preparada en la demostración. Puedes probar: ${chatPedido.mensaje}`
          : 'Esta sede de demostración no tiene respuestas preparadas.',
        fuentes: [],
      }
    )),
  }
}
