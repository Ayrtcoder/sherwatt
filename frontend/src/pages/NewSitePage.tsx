import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Building2, ChartNoAxesColumnIncreasing, Map, ReceiptText, Search } from 'lucide-react'
import { useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api, ApiError } from '@/api'
import { DocumentUpload } from '@/components/DocumentUpload'
import { ProcessingProgress } from '@/components/ProcessingProgress'

const documents = [
  {
    id: 'consumo', title: 'Historial de consumo', icon: ChartNoAxesColumnIncreasing,
    description: 'Usamos el historial de Zeia para ver cuándo y dónde se usa más electricidad.',
    accept: '.csv,.zip', formats: 'Un archivo CSV o ZIP', missing: 'Agrega el historial de consumo.',
  },
  {
    id: 'plano', title: 'Planos eléctricos', icon: Map,
    description: 'Nos ayudan a identificar los equipos eléctricos y cómo están conectados.',
    accept: '.pdf,.png,.jpg', formats: 'Uno o más archivos PDF, PNG o JPG', missing: 'Agrega al menos un plano eléctrico.',
  },
  {
    id: 'recibos', title: 'Recibos de electricidad', icon: ReceiptText,
    description: 'Los usamos para entender qué te cobra la empresa eléctrica y cuánto pagas.',
    accept: '.pdf', formats: 'Uno o más archivos PDF', missing: 'Agrega al menos un recibo de electricidad.',
  },
] as const

type DocumentId = (typeof documents)[number]['id']
type FieldErrors = Partial<Record<'nombre' | DocumentId, string>>

export function NewSitePage() {
  const queryClient = useQueryClient()
  const sending = useRef(false)
  const [name, setName] = useState('')
  const [files, setFiles] = useState<Record<DocumentId, File[]>>({ consumo: [], plano: [], recibos: [] })
  const [errors, setErrors] = useState<FieldErrors>({})
  const upload = useMutation({
    mutationFn: api.crearSede,
    retry: false,
    onSuccess: () => { void queryClient.invalidateQueries({ queryKey: ['sedes'] }) },
    onSettled: () => { sending.current = false },
  })

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (sending.current || upload.data) return

    const nombre = name.trim()
    const [consumo] = files.consumo
    const nextErrors: FieldErrors = { ...errors }
    if (!nombre) nextErrors.nombre = 'Escribe el nombre de la sede.'
    for (const { id, missing } of documents) {
      if (!files[id].length) nextErrors[id] ??= missing
    }
    setErrors(nextErrors)
    const first = (['nombre', ...documents.map(({ id }) => id)] as const)
      .find((field) => nextErrors[field])
    if (first) {
      document.getElementById(first)?.focus()
      return
    }
    if (!consumo) return

    sending.current = true
    upload.mutate({ nombre, consumo, plano: files.plano, recibos: files.recibos })
  }

  return (
    <section aria-labelledby="new-site-title" className="mx-auto max-w-5xl space-y-6">
      <Link to="/" className="inline-flex items-center gap-2 rounded-control text-sm font-semibold text-primary hover:underline">
        <ArrowLeft aria-hidden="true" className="size-4" />
        Volver a Mis sedes
      </Link>
      {upload.data ? (
        <ProcessingProgress created={upload.data} />
      ) : (
        <>
          <header className="space-y-2 rounded-panel bg-foreground p-5 text-card sm:p-8">
            <h1 id="new-site-title" className="font-bold">Agrega una nueva sede</h1>
            <p>Sube los documentos de tu sede para investigar su gasto de electricidad.</p>
          </header>
          <form onSubmit={submit} noValidate aria-busy={upload.isPending}>
            <fieldset disabled={upload.isPending} className="min-w-0 space-y-6">
              <legend className="sr-only">Datos y documentos de la sede</legend>
              <section aria-labelledby="establishment-title" className="max-w-md space-y-2">
                <h2 id="establishment-title" className="mb-3 flex items-center gap-2 font-semibold">
                  <span className="icon-tile"><Building2 aria-hidden="true" className="size-5" /></span>
                  Tu establecimiento
                </h2>
                <label htmlFor="nombre" className="block font-semibold">Nombre de la sede</label>
                <input
                  id="nombre"
                  name="nombre"
                  placeholder="Ej. Tienda del centro"
                  required
                  value={name}
                  aria-invalid={Boolean(errors.nombre)}
                  aria-describedby={errors.nombre ? 'nombre-error' : undefined}
                  onChange={(event) => {
                    setName(event.currentTarget.value)
                    setErrors((current) => ({ ...current, nombre: undefined }))
                  }}
                  className={`w-full rounded-control border bg-card px-3 py-2 placeholder:text-muted-foreground ${errors.nombre ? 'border-destructive' : 'border-input'}`}
                />
                {errors.nombre && <p id="nombre-error" role="alert" className="text-sm text-critical-text">{errors.nombre}</p>}
              </section>
              <section aria-labelledby="documents-title" className="space-y-3 border-t border-border pt-5">
                <h2 id="documents-title" className="font-semibold">Documentos de la investigación</h2>
                <div className="grid gap-4 md:grid-cols-3">
                  {documents.map((group) => (
                    <DocumentUpload
                      key={group.id}
                      {...group}
                      multiple={group.id !== 'consumo'}
                      files={files[group.id]}
                      error={errors[group.id]}
                      onChange={(selection, error) => {
                        setFiles((current) => ({ ...current, [group.id]: selection }))
                        setErrors((current) => ({ ...current, [group.id]: error }))
                      }}
                    />
                  ))}
                </div>
              </section>
              <div className="flex justify-end">
                <button type="submit" className="inline-flex w-full cursor-pointer items-center justify-center gap-2 rounded-control bg-primary px-4 py-3 font-semibold text-primary-foreground disabled:cursor-wait sm:w-auto">
                  <Search aria-hidden="true" className="size-5" />
                  {upload.isPending ? 'Enviando documentos…' : 'Iniciar investigación'}
                </button>
              </div>
            </fieldset>
          </form>
          {upload.isPending && <p role="status" className="text-sm text-muted-foreground">Estamos enviando tus documentos.</p>}
          {upload.isError && (
            <p role="alert" className="text-critical-text">
              {upload.error instanceof ApiError ? upload.error.message : 'No pudimos enviar los documentos. Intenta de nuevo.'}
            </p>
          )}
        </>
      )}
    </section>
  )
}
