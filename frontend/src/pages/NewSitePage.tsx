import { Link } from 'react-router-dom'

export function NewSitePage() {
  return (
    <section>
      <Link to="/" className="underline">Volver a Mis sedes</Link>
      <h1 className="mt-4 text-3xl font-semibold">Agregar sede</h1>
      <p className="mt-4 text-muted-foreground">
        Aquí podrás subir el consumo, el plano eléctrico y los recibos de una sede.
      </p>
    </section>
  )
}
