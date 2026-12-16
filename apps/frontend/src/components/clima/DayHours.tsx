import { Wind } from 'lucide-react'
import { WeatherIcon } from '@/components/ui/WeatherIcon'
import { cn } from '@/lib/utils'
import { hailChip } from '@/lib/granizo'
import { windAbbrEs, windDirectionEs } from '@/lib/forecastRow'
import { describeWeatherIcon } from '@/lib/weatherLabels'
import { GUST_KMH, formatMm, isRainy } from '@/lib/weatherVerdict'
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
}

/**
 * Las horas de un día, dentro de su fila del pronóstico (se abren al tocar el día). Sin pestañas de
 * días: el día ya lo eligió la fila, así los mismos días no se repiten en la página.
 */
export function DayHours({ entries, nowMs, gustFromDeg = null }: Props) {
  if (entries.length === 0) {
    return (
      <p className="text-sm py-2" style={{ color: 'var(--color-muted-foreground)' }}>
        Sin horas para este día.
      </p>
    )
  }
  return (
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
  )
}

function HourCard({ entry, isNow, gustFromDeg }: { entry: HourlyEntry; isNow: boolean; gustFromDeg: number | null }) {
  const rainy = isRainy(entry)
  const mm = entry.precip_mm ?? 0
  const gust = entry.wind_gusts_kmh
  const strongGust = gust !== null && gust !== undefined && gust > GUST_KMH
  const hail = hailChip(entry)
  const gustFrom = windAbbrEs(gustFromDeg)
  const gustFromWords = windDirectionEs(gustFromDeg)

  return (
    <div
      // relative: el .sr-only de adentro es absoluto; sin un ancestro posicionado dentro del
      // scroller, su posición estática (hasta 2000 px a la derecha) ensancha toda la página.
      className="relative shrink-0 flex flex-col items-center gap-1.5 px-3 py-3 rounded-xl"
      style={{
        background: rainy ? 'rgba(90,170,216,0.1)' : 'var(--color-secondary)',
        border: isNow
          ? '1.5px solid rgba(200,168,75,0.55)'
          : rainy ? '1px solid rgba(90,170,216,0.25)' : '1px solid var(--color-border)',
        minWidth: '64px',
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
        code={entry.icon}
        size={36}
        isDay={entry.is_day}
        glow
        label={describeWeatherIcon(entry.icon) ?? undefined}
      />
      <span className="text-sm font-semibold" style={{ color: 'var(--color-foreground)' }}>
        {entry.temp_c !== null ? `${Math.round(entry.temp_c)}°` : '—'}
      </span>
      {rainy && (
        <span className="text-xs whitespace-nowrap" style={{ color: 'var(--color-info)' }}>
          <span aria-hidden="true">{formatMm(mm)}</span>
          <span className="sr-only">Lluvia prevista, {formatMm(mm)}</span>
        </span>
      )}
      {strongGust && (
        <span className="text-xs inline-flex items-center gap-1 whitespace-nowrap" style={{ color: 'var(--color-muted-foreground)' }}>
          <Wind size={12} strokeWidth={2} aria-hidden="true" />
          <span aria-hidden="true">{Math.round(gust)}{gustFrom ? ` del ${gustFrom}` : ''}</span>
          <span className="sr-only">
            Ráfagas de {Math.round(gust)} kilómetros por hora{gustFromWords ? ` del ${gustFromWords}` : ''}
          </span>
        </span>
      )}
      {hail && (
        <span
          className="text-xs font-medium whitespace-nowrap rounded-full px-2 py-0.5"
          style={{ color: 'var(--color-info)', background: 'rgba(90,170,216,0.15)' }}
          title={hail.description}
        >
          <span aria-hidden="true">{hail.label}</span>
          <span className="sr-only">{hail.description}</span>
        </span>
      )}
    </div>
  )
}
