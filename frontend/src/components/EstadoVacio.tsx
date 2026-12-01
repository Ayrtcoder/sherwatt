import type { ReactNode } from 'react'
import { Inbox } from 'lucide-react'

type EstadoVacioProps = {
  titulo: string
  descripcion: string
  accion?: ReactNode
}

export function EstadoVacio({ titulo, descripcion, accion }: EstadoVacioProps) {
  return (
    <div className="space-y-2">
      <p className="flex items-start gap-2 font-semibold">
        <Inbox aria-hidden="true" className="mt-1 size-4 shrink-0 text-muted-foreground" />
        {titulo}
      </p>
      <p className="text-muted-foreground">{descripcion}</p>
      {accion}
    </div>
  )
}
