import { useState } from 'react'
import { Link } from 'react-router-dom'

const sections = [
  { id: 'plata', title: '¿En qué se va tu plata?', description: 'Aquí podrás consultar el gasto de la sede.' },
  { id: 'fallas', title: 'Lo que está fallando', description: 'Aquí podrás consultar los casos de la sede.' },
  { id: 'acciones', title: 'Qué hacer', description: 'Aquí podrás consultar las acciones recomendadas.' },
] as const

export function SitePage() {
  const [section, setSection] = useState<(typeof sections)[number]>(sections[0])

  return (
    <>
      <Link to="/" className="underline">Volver a Mis sedes</Link>
      <h1 className="mt-4 text-3xl font-semibold">Detalle de sede</h1>
      <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,1fr)_16rem]">
        <section aria-labelledby="site-section">
          <div role="group" aria-label="Secciones de la sede" className="flex flex-wrap gap-2 border-b border-border pb-3">
            {sections.map((item) => (
              <button
                key={item.id}
                type="button"
                aria-pressed={section.id === item.id}
                onClick={() => setSection(item)}
                className="cursor-pointer rounded-md px-3 py-2 hover:bg-muted aria-pressed:bg-muted aria-pressed:font-semibold"
              >
                {item.title}
              </button>
            ))}
          </div>
          <h2 id="site-section" className="mt-5 text-xl font-semibold">{section.title}</h2>
          <p className="mt-2 text-muted-foreground">{section.description}</p>
        </section>
        <aside aria-labelledby="chat-title" className="rounded-md border border-border p-4 lg:sticky lg:top-4 lg:self-start">
          <h2 id="chat-title" className="text-xl font-semibold">Chat de la sede</h2>
          <p className="mt-2 text-muted-foreground">Aquí podrás hacer preguntas sobre la sede.</p>
        </aside>
      </div>
    </>
  )
}
