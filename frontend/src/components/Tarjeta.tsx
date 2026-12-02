import type { ComponentPropsWithoutRef } from 'react'
import { cn } from '@/lib/utils'

type TarjetaProps = ComponentPropsWithoutRef<'div'>

export function Tarjeta({ className, ...props }: TarjetaProps) {
  return (
    <div
      {...props}
      className={cn(
        'rounded-panel border border-border bg-card p-4 text-card-foreground shadow-surface',
        className,
      )}
    />
  )
}
