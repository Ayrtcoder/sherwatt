import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

const server = await createServer({ server: { middlewareMode: true, watch: null, ws: false } })
after(() => server.close())
const { default: AccionesSede } = await server.ssrLoadModule('/src/components/AccionesSede.tsx')
const { createMockClient } = await server.ssrLoadModule('/src/api/mocks/index.ts')
const actions = await createMockClient().obtenerAcciones(1)

function render(client = new QueryClient()) {
  return renderToStaticMarkup(h(QueryClientProvider, { client }, h(AccionesSede, { siteId: 1 })))
}

test('F7 muestra las nueve acciones vigentes agrupadas sin alterar el orden ni los montos', () => {
  const client = new QueryClient()
  client.setQueryData(['sede', 1, 'acciones'], actions)
  const html = render(client)
  const text = html.replace(/<[^>]*>/g, '')
  assert.equal((html.match(/<li id="action-\d+"/g) ?? []).length, 9)
  assert.match(html, /id="actions-ya"[\s\S]+id="actions-este_mes"[\s\S]+id="actions-planificar"/)
  const soles = new Intl.NumberFormat('es-PE', { style: 'currency', currency: 'PEN' })
  let position = -1
  for (const action of actions) {
    const title = text.indexOf(action.que_hacer)
    assert.ok(title > position)
    position = title
    const card = text.slice(title)
    assert.ok(card.startsWith(`${action.que_hacer}Ahorro potencial al año${action.ahorro_soles_anio === null ? 'Ahorro por estimar' : soles.format(action.ahorro_soles_anio)}Quién lo hace${action.quien}Costo de implementación${action.costo ?? 'Por cotizar'}`))
  }
  assert.match(text, /Los ahorros son estimados/)
})

test('F7 distingue texto ausente de cero explícito y conserva el orden dentro de un grupo', () => {
  const client = new QueryClient()
  client.setQueryData(['sede', 1, 'acciones'], [
    { ...actions[0], que_hacer: null, quien: null, costo: null, ahorro_soles_anio: 0 },
    actions[1],
  ])
  const html = render(client)
  const text = html.replace(/<[^>]*>/g, '')
  assert.ok(text.indexOf('Acción aún no disponible') < text.indexOf(actions[1].que_hacer))
  assert.match(text, /Responsable por definir/)
  assert.match(text, /Por cotizar/)
  assert.ok(text.includes(new Intl.NumberFormat('es-PE', { style: 'currency', currency: 'PEN' }).format(0)))
  assert.doesNotMatch(text, /Ahorro por estimar/)
})

test('F7 muestra carga, error con reintento y lista vacía', async () => {
  assert.match(render(), /Cargando las acciones/)
  const client = new QueryClient()
  await assert.rejects(client.fetchQuery({ queryKey: ['sede', 1, 'acciones'], queryFn: () => createMockClient('error').obtenerAcciones(1) }))
  const error = render(client)
  assert.match(error, /No encontramos lo que buscas/)
  assert.match(error, /Reintentar/)
  client.setQueryData(['sede', 1, 'acciones'], [])
  assert.match(render(client), /Todavía no hay acciones recomendadas/)
})

test('F11 enlaza todas las acciones de un caso en el orden de la API', () => {
  const client = new QueryClient()
  const first = actions[0]
  const second = { ...actions[1], hallazgo_id: first.hallazgo_id }
  client.setQueryData(['sede', 1, 'acciones'], [first, second, ...actions.slice(2)])
  const html = renderToStaticMarkup(h(QueryClientProvider, { client },
    h(AccionesSede, { siteId: 1, relatedId: first.hallazgo_id })))
  const links = [...html.matchAll(/href="#action-(\d+)"/g)].map((match) => Number(match[1]))
  assert.deepEqual(links, [first.id, second.id])
  assert.match(html, /id="related-actions" tabindex="-1"/)
})
