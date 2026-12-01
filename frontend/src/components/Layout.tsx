import { Link, Outlet } from 'react-router-dom'

export function Layout() {
  return (
    <>
      <header className="border-b border-border bg-background">
        <nav aria-label="Principal" className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-6 py-4">
          <Link to="/" className="inline-flex items-center gap-2 font-heading text-xl font-bold">
            <img src={`${import.meta.env.BASE_URL}sherwatt.svg`} alt="" width={32} height={32} className="size-8 shrink-0" />
            Sherwatt
          </Link>
          <Link to="/" className="underline-offset-4 hover:underline">Mis sedes</Link>
        </nav>
      </header>
      <main className="mx-auto max-w-6xl px-6 py-10">
        <Outlet />
      </main>
    </>
  )
}
