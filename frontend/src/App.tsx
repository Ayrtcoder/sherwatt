import { Link, Route, Routes } from 'react-router-dom'
import { Layout } from '@/components/Layout'
import { SitesPage } from '@/pages/SitesPage'
import { NewSitePage } from '@/pages/NewSitePage'
import { SitePage } from '@/pages/SitePage'

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<SitesPage />} />
        <Route path="sedes/nueva" element={<NewSitePage />} />
        <Route path="sedes/:id" element={<SitePage />} />
        <Route path="*" element={
          <section>
            <h1 className="text-3xl font-semibold">Página no encontrada</h1>
            <Link to="/" className="mt-4 inline-block underline">Volver a Mis sedes</Link>
          </section>
        } />
      </Route>
    </Routes>
  )
}
