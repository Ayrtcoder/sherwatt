import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { IsRestoringProvider, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { createServer } from 'vite'

const server = await createServer({ server: { middlewareMode: true, watch: null, ws: false } })
after(() => server.close())
const { SitesPage } = await server.ssrLoadModule('/src/pages/SitesPage.tsx')
const { createMockClient } = await server.ssrLoadModule('/src/api/mocks/index.ts')
const base = createMockClient()
const { formatSoles } = await server.ssrLoadModule('/src/lib/formatSoles.ts')

function render(client = new QueryClient()) {
  return renderToStaticMarkup(h(QueryClientProvider, { client },
    h(IsRestoringProvider, { value: true }, h(MemoryRouter, null, h(SitesPage)))))
}

test('Mis sedes muestra cifras de la API, su orden y los enlaces', async () => {
  const client = new QueryClient()
  const [site] = await base.listarSedes()
  client.setQueryData(['sedes'], [{ ...site, id: 98, nombre: 'Primera sede', recuperable_anio: 0, fallas: 0 }, site])
  const html = render(client)
  assert.ok(html.indexOf('Primera sede') < html.indexOf(site.nombre))
  assert.equal((html.match(/href="\/sedes\/nueva"/g) ?? []).length, 1)
  assert.doesNotMatch(html.match(/<header[\s\S]*?<\/header>/)?.[0] ?? '', /Agregar sede/)
  assert.ok(html.indexOf('href="/sedes/nueva"') > html.indexOf(`href="/sedes/${site.id}"`))
  assert.match(html, /<a(?=[^>]*href="\/sedes\/1")(?=[^>]*aria-label="Ver análisis de)/)
  assert.match(html, />Lista</)
  const content = html.replace(/<[^>]*>/g, '')
  assert.ok(content.includes(formatSoles(site.gasto_mensual_promedio)))
  assert.ok(content.includes(formatSoles(site.recuperable_anio)))
  assert.match(content, /Dinero recuperable al añoS\/ 0/)
  assert.match(content, /Fallas detectadas0/)
  assert.match(html, new RegExp(`>${site.fallas}</dd>`))
})

test('Mis sedes muestra carga, error recuperable y lista vacía', async () => {
  assert.match(render(), /Cargando tus sedes/)
  const client = new QueryClient()
  await assert.rejects(client.fetchQuery({ queryKey: ['sedes'], queryFn: () => createMockClient('error').listarSedes() }))
  assert.match(render(client), /No encontramos lo que buscas/)
  assert.match(render(client), /Reintentar/)
  client.setQueryData(['sedes'], [])
  const empty = render(client)
  assert.match(empty, /Todavía no tienes sedes/)
  assert.match(empty, /href="\/sedes\/nueva"[^>]*>[\s\S]*?Agregar sede/)
})

test('Mis sedes comunica la etapa y el error sin mostrar métricas de sedes sin analizar', async () => {
  const client = new QueryClient()
  let now = 0
  const processing = createMockClient('procesando', () => now)
  const [site] = await processing.listarSedes()
  client.setQueryData(['sedes'], [site])
  now = 3000
  client.setQueryData(['sede', site.id], await processing.obtenerSede(site.id))
  let html = render(client)
  assert.match(html, /Leyendo los recibos/)
  assert.match(html, /Análisis pendiente/)
  assert.doesNotMatch(html, /Dinero recuperable|Gasto mensual promedio|Fallas detectadas|S\/ 0/)
  assert.doesNotMatch(html, /Ver análisis/)
  client.setQueryData(['sedes'], [{ ...site, estado: 'error' }])
  client.setQueryData(['sede', site.id], { ...await processing.obtenerSede(site.id), estado: 'error', error: 'No pudimos leer el archivo.' })
  html = render(client)
  assert.match(html, /Con error/)
  assert.match(html, /Análisis no disponible/)
  assert.match(html, /No pudimos leer el archivo/)
  assert.doesNotMatch(html, /Dinero recuperable|Gasto mensual promedio|Fallas detectadas|S\/ 0/)
  now = 7500
  client.setQueryData(['sedes'], await processing.listarSedes())
  assert.match(render(client), /Ver análisis/)
})
