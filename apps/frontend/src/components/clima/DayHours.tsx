import { CloudHail, Wind } from 'lucide-react'
import { WeatherIcon } from '@/components/ui/WeatherIcon'
import { cn } from '@/lib/utils'
import { HAIL_LABEL, hailChip } from '@/lib/granizo'
import { windAbbrEs, windDirectionEs } from '@/lib/forecastRow'
import { describeWeatherIcon } from '@/lib/weatherLabels'
import { GUST_KMH, formatMm, isRainy, slotIcon, stormRisk } from '@/lib/weatherVerdict'
import type { HourlyEntry } from '@/lib/api'

interface Props {
  /** Las horas de un día, ya recortadas desde la hora en curso. */
  entries: HourlyEntry[]
  /** Hora de referencia (ms): marca la franja de "Ahora". */
  nowMs: number
  /**
   * De dónde viene el viento dominante del día (grados). Las horas no traen dirección, así que las
   * ráfagas fuertes dicen la del día; sin dato, solo el número.
   */
  gustFromDeg?: number | null
  /** "Cantidad incierta: 15 a 109 mm"; null si la cantidad de lluvia del día no está en duda. */
  uncertainAmount?: string | null
}

/**
 * Renglón de lluvia o de ráfaga de una tarjeta. Está siempre, aunque quede vacío: así todas las
 * tarjetas miden lo mismo y la tira no cambia de alto entre un día seco y uno de tormenta.
 */
const CARD_ROW = 'flex h-4 items-center justify-center gap-1 text-xs whitespace-nowrap'

/**
 * Las horas de un día, dentro de su fila del pronóstico (se abren al tocar el día). Sin pestañas de
 * días: el día ya lo eligió la fila, así los mismos días no se repiten en la página.
 */
export function DayHours({ entries, nowMs, gustFromDeg = null, uncertainAmount = null }: Props) {
  if (entries.length === 0) {
    return (
      <p className="text-sm py-2" style={{ color: 'var(--color-muted-foreground)' }}>
        Sin horas para este día.
      </p>
    )
  }
  const hasHail = entries.some((entry) => hailChip(entry) !== null)
  return (
    <>
      <div
        className="flex gap-2 py-1 overflow-x-auto"
        style={{
          scrollbarWidth: 'thin',
          scrollSnapType: 'x mandatory',
          WebkitOverflowScrolling: 'touch',
          maskImage: 'linear-gradient(to right, black calc(100% - 32px), transparent 100%)',
          WebkitMaskImage: 'linear-gradient(to right, black calc(100% - 32px), transparent 100%)',
        }}
      >
        {entries.map((entry) => (
          <HourCard key={entry.timestamp} entry={entry} isNow={entry.timestamp * 1000 <= nowMs} gustFromDeg={gustFromDeg} />
        ))}
      </div>
      {/* Si la cantidad de lluvia es incierta y qué es el ícono de granizo (solo para quien lo ve: cada
          tarjeta ya lo dice al lector de pantalla). Reserva su alto también vacío. */}
      <p className="mt-1 flex h-4 items-center gap-3 text-xs whitespace-nowrap">
        {uncertainAmount && <span style={{ color: 'var(--color-muted-foreground)' }}>{uncertainAmount}</span>}
        {hasHail && (
          <span aria-hidden="true" className="flex items-center gap-1" style={{ color: 'var(--color-info)' }}>
            <CloudHail size={14} strokeWidth={2} />
            {HAIL_LABEL}
          </span>
        )}
      </p>
    </>
  )
}

function HourCard({ entry, isNow, gustFromDeg }: { entry: HourlyEntry; isNow: boolean; gustFromDeg: number | null }) {
  const rainy = isRainy(entry)
  const mm = entry.precip_mm ?? 0
  const gust = entry.wind_gusts_kmh
  const strongGust = gust !== null && gust !== undefined && gust > GUST_KMH
  const hail = hailChip(entry)
  const storm = stormRisk(entry)
  const gustFrom = windAbbrEs(gustFromDeg)
  const gustFromWords = windDirectionEs(gustFromDeg)

  return (
    <div
      // relative: el .sr-only de adentro es absoluto; sin un ancestro posicionado dentro del
      // scroller, su posición estática (hasta 2000 px a la derecha) ensancha toda la página.
      className="relative shrink-0 w-19 flex flex-col items-center gap-1.5 px-1 py-3 rounded-xl"
      style={{
        background: rainy ? 'rgba(90,170,216,0.1)' : 'var(--color-secondary)',
        border: isNow
          ? '1.5px solid rgba(200,168,75,0.55)'
          : rainy ? '1px solid rgba(90,170,216,0.25)' : '1px solid var(--color-border)',
        scrollSnapAlign: 'start',
      }}
    >
      <span
        className={cn('text-xs', isNow ? 'font-semibold' : 'font-medium')}
        style={{ color: isNow ? 'var(--color-primary)' : 'var(--color-muted-foreground)' }}
      >
        {/* La hora en curso se marca con el borde dorado pero lleva su hora: "Ahora" ya es lo medido
            arriba en el héroe, y esta tarjeta es lo que dice el modelo para esa hora. */}
        {entry.hour_label}
        {isNow && <span className="sr-only"> (hora en curso)</span>}
      </span>
      <WeatherIcon
        code={slotIcon(entry)}
        size={36}
        isDay={entry.is_day}
        glow
        label={storm ? `Riesgo ${storm} de tormentas` : (describeWeatherIcon(entry.icon) ?? undefined)}
      />
      <span className="text-sm font-semibold" style={{ color: 'var(--color-foreground)' }}>
        {entry.temp_c !== null ? `${Math.round(entry.temp_c)}°` : '—'}
      </span>
      <span className={CARD_ROW} style={{ color: 'var(--color-info)' }}>
        {rainy && (
          <>
            <span aria-hidden="true">{formatMm(mm)}</span>
            <span className="sr-only">Lluvia prevista, {formatMm(mm)}</span>
          </>
        )}
        {hail && (
          <>
            <CloudHail size={14} strokeWidth={2} aria-hidden="true" />
            <span className="sr-only">{hail.description}</span>
          </>
        )}
      </span>
      <span className={CARD_ROW} style={{ color: 'var(--color-muted-foreground)' }}>
        {strongGust && (
          <>
            <Wind size={12} strokeWidth={2} aria-hidden="true" />
            <span aria-hidden="true">{Math.round(gust)}{gustFrom ? ` ${gustFrom}` : ''}</span>
            <span className="sr-only">
              Ráfagas de {Math.round(gust)} kilómetros por hora{gustFromWords ? ` del ${gustFromWords}` : ''}
            </span>
          </>
        )}
      </span>
    </div>
  )
}
