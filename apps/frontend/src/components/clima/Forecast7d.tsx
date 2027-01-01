import type { ReactNode } from 'react'
import { Info } from 'lucide-react'
import { missingAnchorNotice } from '@/lib/forecastRow'
import { Forecast7dList } from './Forecast7dList'
import type { DailyEntry, ForecastModelName } from '@/lib/api'
import type { Slot } from '@/lib/weatherVerdict'

interface Props {
  days: DailyEntry[]
  badge?: ReactNode
  /** Franja con lluvia prevista por fecha, cuando hay horas para calcularla. */
  rainWindows?: Record<string, string>
  /** La ráfaga fuerte de cada día (km/h), cuando la hay. */
  gusts?: Record<string, number>
  /**
   * Models that answered. Never named on the card (FRA-334); it only decides whether the partial-data
   * note shows above the days (FRA-336).
   */
  forecastModels?: ForecastModelName[]
  /** Las horas de cada día desde la hora en curso: tocar un día las abre debajo de su fila. */
  hoursByDate?: Record<string, Slot[]>
  nowMs?: number
  openDate?: string | null
  onToggleDay?: (date: string) => void
  /** Una línea con la fuente y la hora del pronóstico, al pie de la lista (FRA-472, M5). */
  sourceLine?: string
}

/**
 * "Día a día": una sola lista de 7 días. Cada día muestra ícono, mínima y máxima y el viento con su
 * dirección; tocarlo abre sus horas. El gráfico y la tira de horas aparte ya no están: repetían lo mismo.
 */
export function Forecast7d({
  days,
  badge,
  rainWindows,
  gusts,
  forecastModels,
  hoursByDate,
  nowMs,
  openDate,
  onToggleDay,
  sourceLine,
}: Props) {
  const partialNotice = missingAnchorNotice(forecastModels)

  return (
    <div
      className="rounded-2xl overflow-hidden"
      style={{ background: 'var(--color-card)', border: '1px solid var(--color-border)' }}
    >
      {/* Los días primero: el encabezado es solo el título, sin nombres de modelos (FRA-341) */}
      <div
        className="px-5 py-4 flex items-center gap-2 min-w-0 flex-wrap"
        style={{ borderBottom: '1px solid var(--color-border)' }}
      >
        <h2
          className="text-base font-semibold shrink-0"
          style={{ fontFamily: 'var(--font-serif)', color: 'var(--color-foreground)' }}
        >
          Día a día
        </h2>
        {badge}
      </div>

      {/* Si falta el modelo de la lluvia, se dice sin nombrar modelos (FRA-336) */}
      {partialNotice && <PartialDataNote text={partialNotice} />}

      <Forecast7dList
        days={days}
        rainWindows={rainWindows}
        gusts={gusts}
        hoursByDate={hoursByDate}
        nowMs={nowMs}
        openDate={openDate}
        onToggleDay={onToggleDay}
      />

      {sourceLine && (
        <p className="px-5 py-3 text-xs" style={{ color: 'var(--color-muted-foreground)', borderTop: '1px solid var(--color-border)' }}>
          {sourceLine}
        </p>
      )}
    </div>
  )
}

interface PartialDataNoteProps {
  text: string
}

/** Línea discreta sobre los días: el texto dice todo, el ícono es solo decorativo. */
function PartialDataNote({ text }: PartialDataNoteProps) {
  return (
    <p
      role="note"
      className="px-5 pt-3 pb-2 flex items-start gap-1.5 text-xs leading-snug"
      style={{ color: 'var(--color-muted-foreground)' }}
    >
      <Info size={14} strokeWidth={1.75} className="mt-px shrink-0" aria-hidden="true" />
      <span>{text}</span>
    </p>
  )
}
