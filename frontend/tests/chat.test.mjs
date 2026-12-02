import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

const server = await createServer({ server: { middlewareMode: true, watch: null, ws: false } })
after(() => server.close())
const { ChatPanel } = await server.ssrLoadModule('/src/components/ChatPanel.tsx')
const { ChatText } = await server.ssrLoadModule('/src/components/ChatText.tsx')
const { chatKey, sendSiteMessage } = await server.ssrLoadModule('/src/lib/siteChat.ts')
const { createMockClient, mockChatQuestion } = await server.ssrLoadModule('/src/api/mocks/index.ts')

test('el chat envía únicamente los turnos previos en orden e impide envíos simultáneos', async () => {
  const client = new QueryClient()
  const calls = []
  const first = Promise.withResolvers()
  const send = async (id, request) => {
    calls.push([id, request])
    return calls.length === 1 ? first.promise : { respuesta: 'Siguiente respuesta', fuentes: [] }
  }
  await sendSiteMessage(client, send, 1, '  \n  ')
  const pending = sendSiteMessage(client, send, 1, '  Primera\npregunta  ')
  await sendSiteMessage(client, send, 1, 'Duplicada')
  assert.deepEqual(calls, [[1, { mensaje: 'Primera\npregunta', historial: [] }]])
  first.resolve({ respuesta: 'Primera respuesta', fuentes: ['Recibo'] })
  await pending
  await sendSiteMessage(client, send, 1, 'Segunda pregunta')
  assert.deepEqual(calls[1], [1, {
    mensaje: 'Segunda pregunta',
    historial: [
      { rol: 'usuario', texto: 'Primera\npregunta' },
      { rol: 'asistente', texto: 'Primera respuesta' },
    ],
  }])
  assert.deepEqual(client.getQueryData(chatKey(1)).messages[1].sources, ['Recibo'])
})

test('reintentar conserva el historial y una respuesta tardía solo modifica su sede', async () => {
  const client = new QueryClient()
  const other = Promise.withResolvers()
  const oldRequest = sendSiteMessage(client, () => other.promise, 1, 'Pregunta de otra sede')
  const response = { respuesta: 'Respuesta actual', fuentes: [] }
  await sendSiteMessage(client, async () => response, 2, 'Pregunta actual')
  const current = client.getQueryData(chatKey(2)).messages
  let firstRequest
  await sendSiteMessage(client, async (_, request) => {
    firstRequest = request
    throw new Error('Se perdió la conexión.')
  }, 2, 'Otra pregunta')
  const failed = client.getQueryData(chatKey(2))
  assert.deepEqual(failed.messages, current)
  assert.equal(failed.failed.error, 'Se perdió la conexión.')
  await sendSiteMessage(client, async (_, request) => {
    assert.deepEqual(request, firstRequest)
    return response
  }, 2, failed.failed.message)
  other.resolve({ respuesta: 'Respuesta de otra sede', fuentes: [] })
  await oldRequest
  assert.equal(client.getQueryData(chatKey(2)).messages.length, 4)
  assert.equal(client.getQueryData(chatKey(2)).messages.filter(({ texto }) => texto === 'Otra pregunta').length, 1)
  assert.equal(client.getQueryData(chatKey(1)).messages[1].texto, 'Respuesta de otra sede')
  assert.ok(client.getQueryData(chatKey(2)).messages.every(({ texto }) => !texto.includes('otra sede')))
})

test('la respuesta de ejemplo y sus fuentes solo se muestran en la sede correspondiente', async () => {
  let time = 0
  const api = createMockClient('normal', () => time)
  const client = new QueryClient()
  const question = mockChatQuestion(1)
  await sendSiteMessage(client, api.enviarChat, 1, question)
  const created = await api.crearSede({ nombre: 'Otra sede' })
  assert.equal(mockChatQuestion(created.id), undefined)
  time += 10_000
  const reply = await api.enviarChat(created.id, { mensaje: question, historial: [] })
  assert.deepEqual(reply.fuentes, [])
  assert.match(reply.respuesta, /no tiene respuestas preparadas/)
  const html = renderToStaticMarkup(h(QueryClientProvider, { client }, h(ChatPanel, {
    siteId: 1, siteName: 'Sede de ejemplo', state: 'lista', unavailable: false,
  })))
  assert.match(html, /Tu detective energético/)
  assert.match(html, /Sede de ejemplo/)
  assert.match(html, /<details.*Fuentes.*Recibos de luz/)
})

test('el chat bloquea la escritura mientras se investiga o si falla la sede', () => {
  for (const [state, status] of [
    ['procesando', /Podrás conversar cuando termine/],
    ['error', /El chat no está disponible/],
  ]) {
    const html = renderToStaticMarkup(h(QueryClientProvider, { client: new QueryClient() }, h(ChatPanel, {
      siteId: 1, state, unavailable: false,
    })))
    assert.match(html, status)
    assert.match(html, /<textarea[^>]*disabled/)
  }
})

test('Markdown básico conserva jerarquía y muestra HTML y enlaces peligrosos como texto', () => {
  const html = renderToStaticMarkup(h(ChatText, {
    text: '## Pistas\n\n- **Recibo**\n- `Consumo`\n\n<img src=x onerror=alert(1)> [clic](javascript:alert(1))',
  }))
  assert.match(html, /<strong>Pistas<\/strong>/)
  assert.match(html, /<ul[^>]*><li><strong>Recibo<\/strong><\/li><li><code>Consumo<\/code>/)
  assert.match(html, /&lt;img/)
  assert.doesNotMatch(html, /<img|<a\b/)
})
