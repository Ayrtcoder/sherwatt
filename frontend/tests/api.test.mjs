import assert from 'node:assert/strict'
import { readFile, readdir } from 'node:fs/promises'
import { after, test } from 'node:test'
import { createServer } from 'vite'

const server = await createServer({
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
})
after(() => server.close())

const { createMockClient } = await server.ssrLoadModule('/src/api/mocks/index.ts')
const { createHttpClient } = await server.ssrLoadModule('/src/api/http.ts')
const fixture = async (name) => JSON.parse(await readFile(new URL(`../../specs/ejemplos_api/${name}.json`, import.meta.url), 'utf8'))
const status = (expected) => (error) => error.name === 'ApiError' && error.status === expected
const upload = {
  nombre: 'Nueva sede',
  consumo: new File(['consumo'], 'consumo.csv'),
  plano: [new File(['plano'], 'plano.pdf'), new File(['plano'], 'plano-2.pdf')],
  recibos: [new File(['recibo'], 'recibo.pdf')],
}

test('los JSON conservan exactamente los ejemplos publicados', async () => {
  const source = new URL('../../specs/ejemplos_api/', import.meta.url)
  const mocks = new URL('../src/api/mocks/', import.meta.url)
  const json = (names) => names.filter((name) => name.endsWith('.json')).sort()
  const files = json(await readdir(source))
  assert.deepEqual(json(await readdir(mocks)), [...files, 'evidencias_salaverry.json'].sort())
  for (const file of files) {
    assert.deepEqual(await readFile(new URL(file, mocks)), await readFile(new URL(file, source)))
  }
})

test('mock normal conserva importes, nulos, orden y asociaciones', async () => {
  const api = createMockClient()
  for (const [actual, name] of [
    [api.health(), 'health'], [api.listarSedes(), 'sedes'], [api.obtenerSede(1), 'sede'],
    [api.obtenerPlata(1), 'plata'], [api.obtenerFallas(1), 'fallas'],
    [api.obtenerAcciones(1), 'acciones'], [api.obtenerPlano(1), 'plano'],
    [api.obtenerEvidencia(1, 6), 'evidencia_serie'], [api.obtenerEvidencia(1, 8), 'evidencia_barras'],
    [api.obtenerEvidencia(1, 11), 'evidencia_plano'],
    [api.enviarChat(1, await fixture('chat_pedido')), 'chat_respuesta'],
  ]) assert.deepEqual(await actual, await fixture(name))
  assert.equal((await api.obtenerEvidencia(1, 9)).tipo, 'serie')
  await assert.rejects(api.obtenerEvidencia(1, 999), /No encontramos ese hallazgo/)
  await assert.rejects(api.obtenerSede(99), status(404))
  assert.deepEqual((await api.enviarChat(1, { mensaje: 'Otra pregunta', historial: [] })).fuentes, [])
})

test('mock permite demora, error y ausencia de fallas', async () => {
  const start = performance.now()
  await createMockClient('cargando').listarSedes()
  assert.ok(performance.now() - start >= 1_000)
  await assert.rejects(createMockClient('error').listarSedes(), status(404))
  const empty = createMockClient('vacio')
  assert.deepEqual(await empty.obtenerFallas(1), [])
  assert.equal((await empty.listarSedes())[0].fallas, 0)
})

test('mock recorre cada etapa y permite crear varias sedes simuladas', async () => {
  let now = 5000
  const api = createMockClient('procesando', () => now)
  assert.deepEqual(await api.crearSede(upload), await fixture('sedes_crear'))
  assert.equal((await api.crearSede(upload)).id, 3)
  assert.equal((await api.listarSedes())[0].gasto_mensual_promedio, null)
  for (const etapa of ['consumo', 'plano', 'recibos', 'analisis', 'textos']) {
    for (const id of [1, 2, 3]) {
      assert.equal((await api.obtenerSede(id)).etapa, etapa)
      assert.equal((await api.obtenerSede(id)).periodo, null)
      await assert.rejects(api.obtenerPlata(id), status(409))
    }
    now += 1500
  }
  assert.equal((await api.obtenerSede(1)).estado, 'lista')
  assert.equal((await api.obtenerSede(2)).etapa, 'listo')
  assert.match((await api.obtenerSede(2)).nombre, /datos de demo/)
  assert.equal((await api.obtenerFallas(2))[0].evidencia_url, '/api/v1/sedes/2/evidencia/6')
})

test('cliente HTTP usa las rutas del contrato y conserva los errores reales', async () => {
  const requests = []
  const base = 'http://localhost:8000/api/v1'
  const api = createHttpClient(`${base}/`, async (url, options) => {
    requests.push({ url, options })
    if (options?.method === 'POST') {
      return Response.json({ error: 'Operación pendiente.' }, { status: url.endsWith('/chat') ? 404 : 405 })
    }
    return Response.json({ estado: 'ok' })
  })
  await Promise.all([
    api.health(), api.listarSedes(), api.obtenerSede(1), api.obtenerPlata(1),
    api.obtenerFallas(1), api.obtenerAcciones(1), api.obtenerEvidencia(1, 6), api.obtenerPlano(1),
  ])
  assert.deepEqual(requests.map(({ url }) => url), [
    '/health', '/sedes', '/sedes/1', '/sedes/1/plata', '/sedes/1/fallas',
    '/sedes/1/acciones', '/sedes/1/evidencia/6', '/sedes/1/plano',
  ].map((path) => base + path))
  await assert.rejects(api.crearSede(upload), status(405))
  const multipart = requests.at(-1).options.body
  assert.deepEqual([...multipart.keys()], ['nombre', 'consumo', 'plano', 'plano', 'recibos'])
  assert.equal(multipart.get('nombre'), upload.nombre)
  const pedido = await fixture('chat_pedido')
  await assert.rejects(api.enviarChat(1, pedido), { message: 'Operación pendiente.', status: 404 })
  const chat = requests.at(-1)
  assert.equal(chat.url, `${base}/sedes/1/chat`)
  assert.equal(chat.options.headers['Content-Type'], 'application/json')
  assert.deepEqual(JSON.parse(chat.options.body), pedido)
})

test('cliente HTTP distingue error del servidor, red y JSON inválido', async () => {
  for (const code of [404, 409, 422, 500]) {
    const api = createHttpClient('/api/v1', async () => Response.json({ error: 'Mensaje público.' }, { status: code }))
    await assert.rejects(api.obtenerSede(1), { message: 'Mensaje público.', status: code })
  }
  const badJson = (code) => createHttpClient('/api/v1', async () => new Response('HTML', { status: code }))
  await assert.rejects(badJson(500).health(), { message: 'No pudimos completar la solicitud.', status: 500 })
  await assert.rejects(badJson(200).health(), /respuesta que no pudimos leer/)
  const disconnected = createHttpClient('/api/v1', async () => { throw new TypeError('Network error') })
  await assert.rejects(disconnected.health(), status(null))
})
