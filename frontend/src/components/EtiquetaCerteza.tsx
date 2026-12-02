import { CircleCheck, CircleHelp } from 'lucide-react'
import { cn } from '@/lib/utils'

type EtiquetaCertezaProps = {
  certeza: 'confirmado' | 'probable'
  className?: string
}

const certaintyLabels = {
  confirmado: {
    text: 'Confirmado con datos',
    icon: CircleCheck,
    tone: 'bg-muted text-muted-foreground',
  },
  probable: {
    text: 'Probable, a verificar',
    icon: CircleHelp,
    tone: 'bg-[color-mix(in_srgb,var(--warning)_12%,var(--surface))] text-warning-text',
  },
}

export function EtiquetaCerteza({ certeza, className }: EtiquetaCertezaProps) {
  const { text, icon: Icon, tone } = certaintyLabels[certeza]

  return (
    <span className={cn('inline-flex max-w-full items-start gap-1 rounded-full px-3 py-1 text-sm font-medium', tone, className)}>
      <Icon aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
      <span className="min-w-0 wrap-anywhere">{text}</span>
    </span>
  )
}
