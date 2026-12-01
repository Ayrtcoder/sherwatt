import { Fragment } from 'react'
import { cn } from '@/lib/utils'

type MontoSolesProps = {
  monto: number | null
  textoSinMonto?: string
  className?: string
}

const solesFormatter = new Intl.NumberFormat('es-PE', {
  style: 'currency',
  currency: 'PEN',
})

export function MontoSoles({ monto, textoSinMonto = 'Monto no disponible', className }: MontoSolesProps) {
  const hasAmount = monto !== null && Number.isFinite(monto)
  const parts = hasAmount ? solesFormatter.formatToParts(monto) : []
  const lastInteger = parts.findLastIndex(({ type }) => type === 'integer')

  return (
    <span
      className={cn(
        'block min-w-0 wrap-anywhere font-sans',
        hasAmount ? 'text-3xl font-semibold tabular-nums' : 'text-sm text-muted-foreground',
        className,
      )}
    >
      {hasAmount ? (
        <>
          {parts.slice(0, lastInteger).map(({ type, value }, index) => (
            <Fragment key={index}>
              {value}
              {type === 'group' && <wbr />}
            </Fragment>
          ))}
          <span className="whitespace-nowrap">{parts.slice(lastInteger).map(({ value }) => value).join('')}</span>
        </>
      ) : textoSinMonto}
    </span>
  )
}
