import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { createServer } from 'vite'

const server = await createServer({ server: { middlewareMode: true, watch: null, ws: false } })
after(() => server.close())
const { formatNumber } = await server.ssrLoadModule('/src/lib/formatNumber.ts')

test('las cifras usan coma decimal, espacio entre millares y hasta 2 decimales', () => {
  assert.equal(formatNumber(0), '0')
  assert.equal(formatNumber(83.7), '83,7')
  assert.equal(formatNumber(83.699125), '83,7')
  assert.equal(formatNumber(12345.5), '12 345,5')
  assert.equal(formatNumber(1234567.891), '1 234 567,89')
  assert.equal(formatNumber(0.2760625), '0,28')
  assert.equal(formatNumber(-1.5), '-1,5')
})

test('un valor que redondea a cero no muestra signo y un valor inválido no muestra NaN', () => {
  assert.equal(formatNumber(-0), '0')
  assert.equal(formatNumber(-0.001), '0')
  assert.equal(formatNumber(NaN), 'Sin dato')
  assert.equal(formatNumber(Infinity), 'Sin dato')
})
