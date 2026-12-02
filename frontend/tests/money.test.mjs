import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { createElement as h } from 'react'
import { renderToReadableStream } from 'react-dom/server'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { createServer } from 'vite'

const server = await createServer({ server: { middlewareMode: true, watch: null, ws: false } })
after(() => server.close())
const { formatSoles } = await server.ssrLoadModule('/src/lib/formatSoles.ts')
const { formatEvidenceDate } = await server.ssrLoadModule('/src/lib/formatMonth.ts')

test('F11 presenta soles enteros con espacios y distingue cero de un monto ausente', () => {
  assert.equal(formatSoles(67108), 'S/ 67 108')
  assert.equal(formatSoles(143799), 'S/ 143 799')
  assert.equal(formatSoles(44420), 'S/ 44 420')
  assert.equal(formatSoles(-1234.5), 'S/ -1 235')
  assert.equal(formatSoles(0), 'S/ 0')
  assert.equal(formatSoles(-0), 'S/ 0')
  assert.equal(formatSoles(null), null)
  assert.equal(formatSoles(NaN), null)
})

test('F11 presenta el día y la hora de la evidencia sin reinterpretar su zona horaria', () => {
  assert.equal(formatEvidenceDate('2026-04-01'), '1 de abril de 2026')
  assert.equal(formatEvidenceDate('2026-04'), 'abril de 2026')
  assert.equal(formatEvidenceDate('2026-04-01T23:10:00-05:00'), '1 de abril de 2026 · 23:10')
  assert.equal(formatEvidenceDate('09:00'), '09:00')
  assert.equal(formatEvidenceDate('2026-02-31'), '2026-02-31')
})
const { SitePage } = await server.ssrLoadModule('/src/pages/SitePage.tsx')
const { createMockClient } = await server.ssrLoadModule('/src/api/mocks/index.ts')
const api = createMockClient()
const site = await api.obtenerSede(1)
const money = await api.obtenerPlata(1)

async function render({ detail = site, data = money, path = '/sedes/1', failure } = {}) {
  const client = new QueryClient()
  if (detail) client.setQueryData(['sede', 1], detail)
  if (data) client.setQueryData(['sede', 1, 'plata'], data)
  if (failure) {
    await assert.rejects(client.fetchQuery({ queryKey: failure, queryFn: () => createMockClient('error').health() }))
  }
  const stream = await renderToReadableStream(h(QueryClientProvider, { client },
    h(MemoryRouter, { initialEntries: [path] }, h(Routes, null, h(Route, { path: '/sedes/:id', element: h(SitePage) }))),
  ))
  await stream.allReady
  return (await new Response(stream).text()).replaceAll('<!-- -->', '')
}

test('F5 muestra el periodo, las cifras del mock y las alternativas textuales', async () => {
  const html = await render()
  const content = html.replace(/<[^>]*>/g, '')
  assert.ok(content.includes(site.nombre))
  const month = new Intl.DateTimeFormat('es-PE', { month: 'long', year: 'numeric', timeZone: 'UTC' })
  assert.ok(content.includes(`De ${month.format(new Date(`${site.periodo.desde}-01T00:00:00Z`))} a ${month.format(new Date(`${site.periodo.hasta}-01T00:00:00Z`))}`))
  assert.ok(content.includes(formatSoles(money.promedio_mensual)))
  assert.ok(content.includes(formatSoles(money.total_periodo)))
  assert.match(content, /distribución por área es estimada/)
  assert.match(html, /aria-label="Gasto mensual y participación por área/)
  assert.match(html, /aria-label="Barras apiladas/)
  assert.match(html, /<details[^>]*>\s*<summary>Explorar detalle mensual<\/summary>/)
  for (const { area, porcentaje } of money.por_area) assert.ok(content.includes(`${porcentaje} %`) && content.includes(area))
  let previous = -1
  for (const { total } of money.por_mes) {
    const position = content.indexOf(formatSoles(total), previous + 1)
    assert.ok(position > previous, `Total mensual en orden: ${total}`)
    previous = position
  }
  for (const label of ['Lo que está fallando', 'Qué hacer', 'Tu detective energético']) assert.ok(content.includes(label))
})

test('F5 muestra respaldos para hallazgos sin texto y omite el aviso cuando el reparto no es estimado', async () => {
  const html = await render({ data: {
    ...money, es_estimado: false,
    hallazgos: [{ ...money.hallazgos[0], titulo: null, explicacion: null, soles_mes: null }],
  } })
  assert.match(html, /Hallazgo sin título disponible/)
  assert.match(html, /La explicación de este hallazgo aún no está disponible/)
  assert.match(html, /Sin costo directo/)
  assert.doesNotMatch(html, /distribución por área es estimada/)
})

test('F5 maneja carga, procesamiento, errores y ausencia de gasto', async () => {
  assert.match(await render({ detail: null }), /Cargando la sede/)
  assert.match(await render({ data: null }), /Cargando el gasto/)
  const processing = await render({ detail: { ...site, estado: 'procesando', etapa: 'recibos', periodo: null } })
  assert.match(processing, /Estamos procesando esta sede/)
  assert.doesNotMatch(processing, /Gasto mensual promedio/)
  assert.match(await render({ detail: { ...site, estado: 'error', error: 'No pudimos leer los recibos.' } }), /No pudimos leer los recibos/)
  assert.match(await render({ detail: null, failure: ['sede', 1] }), /Reintentar/)
  assert.match(await render({ data: null, failure: ['sede', 1, 'plata'] }), /Reintentar/)
  assert.match(await render({ path: '/sedes/no-existe' }), /No encontramos esa sede/)
  assert.match(await render({ data: { ...money, por_area: [], por_mes: [], hallazgos: [] } }), /Todavía no hay datos de gasto/)
})
