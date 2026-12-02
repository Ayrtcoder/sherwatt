import { CircleCheck, Upload, X, type LucideIcon } from 'lucide-react'
import { useRef, useState } from 'react'
import { Tarjeta } from '@/components/Tarjeta'

type DocumentUploadProps = {
  id: string
  title: string
  description: string
  formats: string
  accept: string
  icon: LucideIcon
  multiple?: boolean
  files: File[]
  error?: string
  onChange: (files: File[], error?: string) => void
}

export function DocumentUpload({
  id, title, description, formats, accept, icon: Icon, multiple, files, error, onChange,
}: DocumentUploadProps) {
  const input = useRef<HTMLInputElement>(null)
  const picker = useRef<HTMLButtonElement>(null)
  const dragDepth = useRef(0)
  const [dragging, setDragging] = useState(false)

  function select(incoming: File[]) {
    if (!incoming.length) return
    if (!multiple && incoming.length > 1) {
      onChange(files, 'Selecciona un solo archivo de consumo.')
      return
    }

    const extensions = accept.split(',')
    const valid: File[] = []
    const rejected: string[] = []
    for (const file of incoming) {
      if (extensions.some((extension) => file.name.toLowerCase().endsWith(extension))) {
        valid.push(file)
      } else {
        rejected.push(file.name)
      }
    }
    const message = rejected.length ? `No se agregaron estos archivos: ${rejected.join(', ')}. Usa ${formats}.` : undefined
    const next = multiple ? [...files, ...valid] : valid
    onChange(valid.length ? next : files, message)
  }

  return (
    <Tarjeta role="group" aria-labelledby={`${id}-title`} className="flex min-w-0 flex-col gap-3">
      <div className="flex items-start gap-3 md:min-h-28 lg:min-h-24">
        <span className="icon-tile">
          <Icon aria-hidden="true" className="size-5" />
        </span>
        <div>
          <h2 id={`${id}-title`} className="text-base font-bold">{title}</h2>
          <p className="mt-1 text-sm text-muted-foreground">{description}</p>
        </div>
      </div>
      <input
        ref={input}
        type="file"
        hidden
        accept={accept}
        multiple={multiple}
        onChange={(event) => {
          select(Array.from(event.currentTarget.files ?? []))
          event.currentTarget.value = ''
        }}
      />
      <button
        ref={picker}
        id={id}
        type="button"
        aria-label={`${!multiple && files.length ? 'Reemplazar archivo' : multiple ? 'Seleccionar archivos' : 'Seleccionar archivo'} de ${title.toLowerCase()}`}
        aria-describedby={`${id}-formats${error ? ` ${id}-error` : ''}`}
        aria-invalid={Boolean(error)}
        onClick={() => input.current?.click()}
        onDragEnter={(event) => {
          if (!event.dataTransfer.types.includes('Files')) return
          event.preventDefault()
          dragDepth.current++
          setDragging(true)
        }}
        onDragOver={(event) => {
          event.preventDefault()
          event.dataTransfer.dropEffect = 'copy'
        }}
        onDragLeave={() => {
          dragDepth.current = Math.max(0, dragDepth.current - 1)
          if (!dragDepth.current) setDragging(false)
        }}
        onDrop={(event) => {
          event.preventDefault()
          dragDepth.current = 0
          setDragging(false)
          if (!event.currentTarget.matches(':disabled')) select(Array.from(event.dataTransfer.files))
        }}
        className={`flex min-h-28 w-full cursor-pointer flex-col items-center justify-center gap-1 rounded-control border border-dashed p-3 text-center text-sm hover:bg-background disabled:cursor-wait ${error ? 'border-destructive' : 'border-input'} ${dragging ? 'bg-background ring-1 ring-ring' : ''}`}
      >
        <Upload aria-hidden="true" className="size-5 text-primary" />
        <span className="font-semibold text-primary">
          {!multiple && files.length ? 'Reemplazar archivo' : multiple ? 'Seleccionar archivos' : 'Seleccionar archivo'}
        </span>
        <span className="text-muted-foreground">o arrastra {multiple ? 'los archivos' : 'el archivo'} aquí</span>
      </button>
      <p id={`${id}-formats`} className="text-sm text-muted-foreground">{formats}</p>
      {error && (
        <div className="space-y-1">
          <p id={`${id}-error`} role="alert" className="break-words text-sm text-critical-text">{error}</p>
          {files.length > 0 && (
            <button
              type="button"
              className="cursor-pointer rounded-control text-left text-sm font-semibold text-primary underline"
              onClick={() => {
                onChange(files)
                picker.current?.focus()
              }}
            >
              Usar los archivos seleccionados
            </button>
          )}
        </div>
      )}
      {files.length > 0 && (
        <ul aria-label={`Archivos seleccionados de ${title.toLowerCase()}`} className="space-y-2">
          {files.map((file, index) => (
            <li key={index} className="flex items-center gap-2 rounded-control bg-[var(--chart-hover)] px-2 text-sm">
              <CircleCheck aria-hidden="true" className="size-4 shrink-0 text-success-text" />
              <span className="min-w-0 flex-1 break-words">{file.name}</span>
              <button
                type="button"
                aria-label={`Retirar ${file.name}`}
                className="shrink-0 cursor-pointer rounded-control p-2 hover:bg-muted"
                onClick={() => {
                  onChange(files.filter((_, position) => position !== index))
                  picker.current?.focus()
                }}
              >
                <X aria-hidden="true" className="size-4" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </Tarjeta>
  )
}
