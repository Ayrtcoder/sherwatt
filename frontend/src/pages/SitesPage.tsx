import { Link } from 'react-router-dom'

export function SitesPage() {
  return (
    <section>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-3xl font-semibold">Mis sedes</h1>
        <Link to="/sedes/nueva" className="rounded-md bg-primary px-4 py-2 font-medium text-primary-foreground">
          Agregar sede
        </Link>
      </div>
      <p className="mt-6 text-muted-foreground">Aquí podrás consultar tus sedes.</p>
    </section>
  )
}
