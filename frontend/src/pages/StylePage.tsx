import { useState } from 'react'
import { Link } from 'react-router-dom'
import { EstadoCarga } from '@/components/EstadoCarga'
import { EstadoError } from '@/components/EstadoError'
import { EstadoVacio } from '@/components/EstadoVacio'
import { EtiquetaCerteza } from '@/components/EtiquetaCerteza'
import { MontoSoles } from '@/components/MontoSoles'
import { Tarjeta } from '@/components/Tarjeta'

const palette = [
  ['Deep Petrol', '--deep-petrol', 'Texto principal e identidad'],
  ['Active Teal', '--active-teal', 'Acción principal'],
  ['Energy Cyan', '--energy-cyan', 'Acento de marca'],
  ['Smart Mint', '--smart-mint', 'Acento suave'],
  ['Background', '--background', 'Fondo general'],
  ['Surface', '--surface', 'Tarjetas y paneles'],
  ['Border', '--border', 'Separación decorativa'],
  ['Secondary Text', '--secondary-text', 'Texto secundario'],
  ['Success', '--success', 'Ahorro'],
  ['Warning', '--warning', 'A verificar'],
  ['Critical', '--critical', 'Falla'],
  ['Acción bajo el cursor', '--primary-hover', 'Fondo de acción al pasar el cursor'],
  ['Texto de ahorro', '--success-text', 'Variante de texto'],
  ['Texto de advertencia', '--warning-text', 'Variante de texto'],
  ['Texto de falla', '--critical-text', 'Variante de texto'],
  ['Indicador de foco', '--ring', 'Contorno de teclado'],
  ['Borde de control', '--input', 'Límite de un control'],
] as const

const amounts = [
  { label: 'Positivo', amount: 125 },
  { label: 'Negativo', amount: -45 },
  { label: 'Cero', amount: 0 },
  { label: 'Centavos', amount: 12.35 },
  { label: 'Cifra larga', amount: 9_876_543_210_123.45 },
  { label: 'Dato no disponible', amount: null },
] as const

export default function StylePage() {
  const [selected, setSelected] = useState(false)
  const [loading, setLoading] = useState(false)
  const [retries, setRetries] = useState(0)

  return (
    <div className="space-y-8">
      <section aria-labelledby="style-title" className="space-y-2">
        <div aria-hidden="true" className="h-1 w-16 rounded-control bg-(image:--highlight-gradient)" />
        <h1 id="style-title" className="font-bold">Híbrido Sherwatt</h1>
        <p className="text-muted-foreground">Catálogo de desarrollo del sistema visual de Sherwatt.</p>
        <p className="font-semibold">Datos ilustrativos</p>
      </section>

      <section aria-labelledby="style-brand" className="space-y-4">
        <h2 id="style-brand" className="font-semibold">Identidad de marca</h2>
        <Tarjeta className="space-y-4">
          <div className="flex flex-wrap items-center gap-3">
            <img src={`${import.meta.env.BASE_URL}sherwatt.svg`} alt="" width={48} height={48} className="shrink-0" />
            <div>
              <p className="font-heading text-section-title font-bold">Sherwatt</p>
              <p className="text-muted-foreground">Tu detective energético</p>
            </div>
          </div>
          <ul className="flex flex-wrap items-end gap-4" aria-label="Tamaños del isotipo">
            {[16, 24, 32, 48, 64].map((size) => (
              <li key={size} className="flex flex-col items-center gap-2 text-sm text-muted-foreground">
                <img src={`${import.meta.env.BASE_URL}sherwatt.svg`} alt="" width={size} height={size} />
                <span>{size} px</span>
              </li>
            ))}
          </ul>
        </Tarjeta>
      </section>

      <section aria-labelledby="style-colors" className="space-y-4">
        <h2 id="style-colors" className="font-semibold">Colores</h2>
        <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {palette.map(([name, token, purpose]) => (
            <li key={token} className="space-y-2">
              <div aria-hidden="true" className="h-10 rounded-control border border-border" style={{ backgroundColor: `var(${token})` }} />
              <div className="font-medium">{name}</div>
              <p className="text-sm text-muted-foreground">{purpose}</p>
              <code className="text-sm wrap-anywhere">{token}</code>
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="style-fonts" className="space-y-4">
        <h2 id="style-fonts" className="font-semibold">Tipografía</h2>
        <Tarjeta className="space-y-2">
          <p className="font-heading text-page-title font-bold">Plus Jakarta Sans · Título de página</p>
          <p className="font-heading text-section-title font-semibold">Plus Jakarta Sans · Título de sección</p>
          <p className="font-sans">Inter · Contenido y cifras</p>
          <p className="text-sm text-muted-foreground">Inter · Texto secundario</p>
        </Tarjeta>
      </section>

      <section aria-labelledby="style-surfaces" className="space-y-4">
        <h2 id="style-surfaces" className="font-semibold">Espaciado, radios y sombras</h2>
        <ul className="flex flex-wrap items-end gap-4">
          {[['4 px', 'w-1'], ['8 px', 'w-2'], ['12 px', 'w-3'], ['16 px', 'w-4'], ['24 px', 'w-6'], ['32 px', 'w-8']].map(([label, width]) => (
            <li key={label} className="space-y-1 text-sm">
              <div aria-hidden="true" className={`h-2 bg-primary ${width}`} />
              <span>{label}</span>
            </li>
          ))}
        </ul>
        <div className="grid gap-4 sm:grid-cols-3">
          <div className="rounded-control border border-border bg-card p-4">Radio de control</div>
          <div className="rounded-panel border border-border bg-card p-4 shadow-surface">Radio de panel y sombra suave</div>
          <div className="rounded-panel border border-border bg-card p-4 shadow-overlay">Sombra de capa superpuesta</div>
        </div>
      </section>

      <section aria-labelledby="style-card" className="space-y-4">
        <h2 id="style-card" className="font-semibold">Tarjeta</h2>
        <div className="grid gap-4 sm:grid-cols-2">
          <Tarjeta>Consumo en horario de cierre</Tarjeta>
          <Tarjeta className="space-y-2">
            <p>Importe de referencia</p>
            <MontoSoles monto={125} />
            <Link to="/" className="inline-block underline underline-offset-4">Volver a Mis sedes</Link>
          </Tarjeta>
        </div>
      </section>

      <section aria-labelledby="style-amount" className="space-y-4">
        <h2 id="style-amount" className="font-semibold">Monto en soles</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {amounts.map(({ label, amount }) => (
            <Tarjeta key={label} className="min-w-0 space-y-2">
              <p className="text-sm text-muted-foreground">{label}</p>
              <MontoSoles monto={amount} />
            </Tarjeta>
          ))}
        </div>
      </section>

      <section aria-labelledby="style-certainty" className="space-y-4">
        <h2 id="style-certainty" className="font-semibold">Certeza de un hallazgo</h2>
        <div className="grid gap-4 sm:grid-cols-2">
          <Tarjeta className="space-y-2">
            <p>Hubo consumo con la sede cerrada</p>
            <EtiquetaCerteza certeza="confirmado" />
          </Tarjeta>
          <Tarjeta className="space-y-2">
            <p>Un cobro requiere revisión</p>
            <EtiquetaCerteza certeza="probable" />
          </Tarjeta>
        </div>
      </section>

      <section aria-labelledby="style-controls" className="space-y-4">
        <h2 id="style-controls" className="font-semibold">Controles interactivos</h2>
        <Tarjeta className="flex flex-wrap items-center gap-4">
          <Link to="/sedes/nueva" className="rounded-control bg-primary px-4 py-2 font-medium text-primary-foreground">Agregar sede</Link>
          <button type="button" aria-pressed={selected} onClick={() => setSelected(!selected)} className="rounded-control px-3 py-2 hover:bg-muted aria-pressed:bg-muted aria-pressed:font-semibold">
            Selección de ejemplo
          </button>
        </Tarjeta>
      </section>

      <section aria-labelledby="style-states" className="space-y-4">
        <h2 id="style-states" className="font-semibold">Carga, error y ausencia de datos</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <Tarjeta className="space-y-3">
            <EstadoCarga mensaje="Cargando los recibos…" anunciar={false} />
            <button type="button" aria-pressed={loading} onClick={() => setLoading(!loading)} className="rounded-control border border-input px-3 py-2 hover:bg-muted aria-pressed:bg-muted">
              Simular carga
            </button>
            <EstadoCarga mensaje="Cargando el plano…" activo={loading} />
          </Tarjeta>
          <Tarjeta className="space-y-3">
            <EstadoError mensaje="No pudimos abrir los recibos." onReintentar={() => setRetries((count) => count + 1)} />
            <p role="status" className="text-sm text-muted-foreground">{retries > 0 && `Reintento de ejemplo realizado: ${retries}.`}</p>
          </Tarjeta>
          <Tarjeta>
            <EstadoVacio titulo="Todavía no hay recibos" descripcion="Agrega una sede y sube sus recibos para consultar el gasto." accion={<Link to="/sedes/nueva" className="inline-block underline underline-offset-4">Ir a Agregar sede</Link>} />
          </Tarjeta>
        </div>
      </section>
    </div>
  )
}
