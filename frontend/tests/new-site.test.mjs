import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { IsRestoringProvider, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { createServer } from 'vite'

const server = await createServer({ server: { middlewareMode: true, watch: null, ws: false } })
after(() => server.close())
const { NewSitePage } = await server.ssrLoadModule('/src/pages/NewSitePage.tsx')
const { ProcessingProgress } = await server.ssrLoadModule('/src/components/ProcessingProgress.tsx')
const { createHttpClient } = await server.ssrLoadModule('/src/api/http.ts')
const created = { id: 42, estado: 'procesando', etapa: 'consumo' }

function render(component, props, client = new QueryClient()) {
  return renderToStaticMarkup(h(QueryClientProvider, { client },
    h(IsRestoringProvider, { value: true }, h(MemoryRouter, null, h(component, props)))))
}

test('el formulario ofrece los tres selectores con sus formatos y una acción principal', () => {
  const html = render(NewSitePage)
  assert.match(html, /Agrega una nueva sede/)
  assert.match(html, /<label[^>]*for="nombre"[^>]*>Nombre de la sede/)
  assert.match(html, /type="file" hidden="" accept="\.csv,\.zip"\s*\/>/)
  assert.match(html, /type="file" hidden="" accept="\.pdf,\.png,\.jpg" multiple=""/)
  assert.match(html, /type="file" hidden="" accept="\.pdf" multiple=""/)
  assert.match(html, /<button[^>]*type="submit"[^>]*>.*Iniciar investigación/)
})

test('el seguimiento de la sede creada distingue etapas y conserva el error del procesamiento', () => {
  const client = new QueryClient()
  const key = ['sede', created.id]
  client.setQueryData(key, { ...created, etapa: 'recibos' })
  const html = render(ProcessingProgress, { created }, client)
  const steps = html.match(/<li\b.*?<\/li>/g)
  assert.equal(steps.length, 6)
  assert.match(steps[0], /Revisando tu historial de consumo.*Completada/)
  assert.match(steps[2], /aria-current="step".*Revisando tus recibos.*En curso/)
  assert.match(steps[5], /Investigación completada.*Pendiente/)

  const error = 'El archivo de consumo no contiene un CSV. Sube el archivo que exporta Zeia.'
  client.setQueryData(key, { ...created, estado: 'error', error })
  const failed = render(ProcessingProgress, { created }, client)
  assert.ok(failed.includes(error))
  assert.match(failed, /Revisando tu historial de consumo.*Con error/)
  assert.doesNotMatch(failed, /Reintentar/)
})

test('el cliente recibe el ID de creación y el navegador genera el boundary de carga', async () => {
  const api = createHttpClient('http://localhost/api/v1', async (url, options) => {
    const request = new Request(url, options)
    assert.equal(request.method, 'POST')
    assert.equal(new URL(url).pathname, '/api/v1/sedes')
    assert.match(request.headers.get('content-type'), /^multipart\/form-data; boundary=.+/)
    const form = await request.formData()
    assert.deepEqual([...form.keys()], ['nombre', 'consumo', 'plano', 'plano', 'recibos'])
    assert.equal(form.get('consumo').name, 'consumo.zip')
    return Response.json(created, { status: 202 })
  })
  const file = (name) => new File(['datos'], name)
  assert.deepEqual(await api.crearSede({
    nombre: 'Nueva sede',
    consumo: file('consumo.zip'),
    plano: [file('hoja.pdf'), file('hoja.png')],
    recibos: [file('recibo.pdf')],
  }), created)
})
