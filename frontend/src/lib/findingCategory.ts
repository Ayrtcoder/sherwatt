import { Building2, Clock, FolderSearch, ReceiptText, Wrench, type LucideIcon } from 'lucide-react'

const operation = { label: 'Operación y horarios', action: 'Ajuste operativo', icon: Clock }
const equipment = { label: 'Equipos y rendimiento', action: 'Mantenimiento', icon: Wrench }
const installation = { label: 'Instalaciones eléctricas', action: 'Inspección técnica', icon: Building2 }
const billing = { label: 'Facturación', action: 'Revisión administrativa', icon: ReceiptText }

const categories: Partial<Record<string, { label: string; action: string; icon: LucideIcon }>> = {
  noches_anomalas: operation,
  causa_horario_caro: operation,
  equipo_apagado: equipment,
  banco_condensadores: equipment,
  equipos_en_paralelo: equipment,
  factor_potencia: equipment,
  plano_vs_real: installation,
  sin_medir: installation,
  reparto_por_area: installation,
  limite_contrato: billing,
  cobro_vad: billing,
  precio_energia: billing,
}

export function findingCategory(detector?: string) {
  return (detector && Object.hasOwn(categories, detector) && categories[detector]) || { label: 'Caso', action: 'Intervención', icon: FolderSearch }
}
