import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { after, test } from 'node:test'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

const server = await createServer({ server: { middlewareMode: true, watch: null, ws: false } })
after(() => server.close())
const { default: FallasSede } = await server.ssrLoadModule('/src/components/FallasSede.tsx')
const { EvidenciaContenido } = await server.ssrLoadModule('/src/components/EvidenciaContenido.tsx')
const { EvidenciaConsulta } = await server.ssrLoadModule('/src/components/EvidenciaModal.tsx')
const { createMockClient } = await server.ssrLoadModule('/src/api/mocks/index.ts')
const { ApiError } = await server.ssrLoadModule('/src/api/client.ts')
const api = createMockClient()

function render(component, props, client = new QueryClient()) {
  return renderToStaticMarkup(h(QueryClientProvider, { client }, h(component, props)))
}

test('F6 mantiene el orden de los casos, certeza y respaldos de valores ausentes', async () => {
  const client = new QueryClient()
  const findings = await api.obtenerFallas(1)
  client.setQueryData(['sede', 1, 'fallas'], findings)
  const html = render(FallasSede, { siteId: 1 }, client)
  let previous = -1
  for (const finding of findings) {
    const index = html.indexOf(`id="finding-${finding.id}-title"`)
    assert.ok(index > previous)
    previous = index
  }
  assert.equal((html.match(/aria-label="Ver pistas/g) ?? []).length, findings.length)
  for (const text of ['Ahorro posible al mes', 'Probable, a verificar', 'Sin costo directo', 'la causa la confirma mantenimiento']) {
    assert.ok(html.toLowerCase().includes(text.toLowerCase()), text)
  }
  assert.doesNotMatch(html, /role="dialog"/)
  client.setQueryData(['sede', 1, 'fallas'], [{ ...findings[0], titulo: null, explicacion: null, soles_mes: null }])
  const fallback = render(FallasSede, { siteId: 1 }, client)
  assert.match(fallback, /Caso sin título disponible/)
  assert.match(fallback, /La explicación de este caso aún no está disponible/)
  assert.match(fallback, /Costo directo no informado/)
  assert.doesNotMatch(fallback, /Sin costo directo/)
  client.setQueryData(['sede', 1, 'fallas'], await createMockClient('vacio').obtenerFallas(1))
  assert.match(render(FallasSede, { siteId: 1 }, client), /No se detectaron fallas/)
})

test('F6 renderiza las cuatro variantes con fuentes, unidades y alternativas textuales', async () => {
  const recibo = JSON.parse(await readFile(new URL('../src/api/mocks/evidencia_recibo.json', import.meta.url), 'utf8'))
  for (const [evidence, marker] of [
    [await api.obtenerEvidencia(1, 6), /Gráfico temporal de líneas/],
    [await api.obtenerEvidencia(1, 8), /Gráfico de barras/],
    [await api.obtenerEvidencia(1, 11), /Comparación entre el plano y lo que se midió/],
    [recibo, /Conceptos e importes del recibo/],
  ]) {
    const html = render(EvidenciaContenido, { evidence })
    assert.ok(html.indexOf('¿Qué nos muestra esta pista?') < html.search(marker))
    assert.match(html, marker)
    assert.match(html, /Fuente:/)
    assert.ok(html.includes(evidence.fuente))
  }
  const line = await api.obtenerEvidencia(1, 6)
  line.series[0].puntos[0].y = null
  assert.match(render(EvidenciaContenido, { evidence: line }), /Sin medición/)
  const plan = await api.obtenerEvidencia(1, 11)
  plan.elementos[0].valor_medido = null
  assert.match(render(EvidenciaContenido, { evidence: plan }), /Sin medición/)
})

test('F6 orienta la lectura y conserva la incertidumbre y el contexto técnico', async () => {
  const cases = await api.obtenerFallas(1)
  const charge = cases.find((finding) => finding.detector === 'cobro_vad')
  const evidence = await api.obtenerEvidencia(1, charge.id)
  let html = render(EvidenciaContenido, { evidence, finding: charge })
  assert.match(html, /Fíjate en/)
  assert.match(html, /Los kW indican cuánta electricidad se usa a la vez/)
  assert.match(html, /La conclusión es probable y está por verificar/)
  assert.match(html, /A verificar con el proveedor/)
  evidence.series[0].puntos = evidence.series[0].puntos.map((point) => ({ ...point, y: null }))
  html = render(EvidenciaContenido, { evidence, finding: charge })
  assert.doesNotMatch(html, /Fíjate en/)
  assert.match(html, /Sin medición/)
})

test('F6 asocia las evidencias adicionales a los IDs devueltos por el backend', async () => {
  const raw = await readFile(new URL('../src/api/mocks/evidencias_salaverry.json', import.meta.url), 'utf8')
  const additional = JSON.parse(raw)
  assert.deepEqual(Object.keys(additional).map(Number), [1, 2, 3, 4, 5, 7, 9, 10, 12, 13])
  for (const [id, payload] of Object.entries(additional)) {
    assert.deepEqual(await api.obtenerEvidencia(1, Number(id)), payload)
  }
})

test('F6 distingue carga, error con reintento y evidencia no disponible', async () => {
  const key = ['sede', 1, 'evidencia', 6]
  const props = { siteId: 1, findingId: 6 }
  assert.match(render(EvidenciaConsulta, props), /Cargando las pistas/)
  for (const [status, text] of [[404, /Pistas no disponibles/], [500, /Reintentar/]]) {
    const client = new QueryClient()
    await assert.rejects(client.fetchQuery({ queryKey: key, queryFn: () => { throw new ApiError('Mensaje del servidor.', status) } }))
    const html = render(EvidenciaConsulta, props, client)
    assert.match(html, text)
    assert.match(html, /Mensaje del servidor/)
  }
})

test('F11 compara las referencias nocturnas y omite la comparación si falta una medición', async () => {
  const finding = (await api.obtenerFallas(1)).find(({ detector }) => detector === 'noches_anomalas')
  const evidence = structuredClone(await api.obtenerEvidencia(1, finding.id))
  const night = evidence.series.find(({ nombre }) => nombre === 'Noche típica')
  const best = evidence.series.find(({ nombre }) => nombre === 'Las mejores noches')
  const format = new Intl.NumberFormat('es-PE', { maximumFractionDigits: 20 })
  let html = render(EvidenciaContenido, { finding, evidence })
  assert.match(html, /Referencias del periodo/)
  assert.ok(html.includes(`Mejores noches registradas · ${format.format(best.puntos[0].y)} ${evidence.unidad}`))
  for (const point of night.puntos) point.y = null
  html = render(EvidenciaContenido, { finding, evidence })
  assert.doesNotMatch(html, /Ver valores de esta comparación/)
  assert.match(html, /Sin medición/)
})
