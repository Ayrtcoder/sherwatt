import { LoaderCircle } from 'lucide-react'

type EstadoCargaProps = {
  mensaje?: string
  activo?: boolean
  anunciar?: boolean
}

export function EstadoCarga({ mensaje = 'Cargando información…', activo = true, anunciar = true }: EstadoCargaProps) {
  return (
    <div role={anunciar ? 'status' : undefined}>
      {activo && (
        <p className="flex items-start gap-2 text-muted-foreground">
          <LoaderCircle aria-hidden="true" className="mt-1 size-4 shrink-0 text-primary motion-safe:animate-spin" />
          {mensaje}
        </p>
      )}
    </div>
  )
}
