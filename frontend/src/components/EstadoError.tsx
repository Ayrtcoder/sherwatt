import { CircleAlert } from 'lucide-react'

type EstadoErrorProps = {
  mensaje: string
  onReintentar?: () => void
}

export function EstadoError({ mensaje, onReintentar }: EstadoErrorProps) {
  return (
    <div className="space-y-3">
      <p className="flex items-start gap-2 text-critical-text">
        <CircleAlert aria-hidden="true" className="mt-1 size-4 shrink-0" />
        <span><strong>Error.</strong> {mensaje}</span>
      </p>
      {onReintentar && (
        <button type="button" onClick={onReintentar} className="rounded-control bg-primary px-4 py-2 font-medium text-primary-foreground">
          Reintentar
        </button>
      )}
    </div>
  )
}
