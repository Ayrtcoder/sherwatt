import { formatSoles } from '@/lib/formatSoles'
import { cn } from '@/lib/utils'

type MontoSolesProps = {
  monto: number | null
  textoSinMonto?: string
  className?: string
}

export function MontoSoles({ monto, textoSinMonto = 'Monto no disponible', className }: MontoSolesProps) {
  const amount = formatSoles(monto)

  return (
    <span
      className={cn(
        'block min-w-0 wrap-anywhere font-sans',
        amount !== null ? 'text-3xl font-semibold tabular-nums' : 'text-sm text-muted-foreground',
        className,
      )}
    >
      {amount ?? textoSinMonto}
    </span>
  )
}
