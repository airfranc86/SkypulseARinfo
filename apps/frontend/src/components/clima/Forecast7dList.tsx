import { ChevronDown, Droplets } from 'lucide-react'
import { WeatherIcon } from '@/components/ui/WeatherIcon'
import { WindArrow } from '@/components/ui/WindArrow'
import { cn } from '@/lib/utils'
import { formatShortDate } from '@/lib/dates'
import {
  TREND_NOTICE,
  describeRow,
  describeUncertainAmount,
  describeWindChip,
  isFirstTrendDay,
  tempBar,
  weekRange,
} from '@/lib/forecastRow'
import type { RowText, WindChip } from '@/lib/forecastRow'
import { DayHours } from './DayHours'
import { dayRowId } from './anchors'
import type { DailyEntry } from '@/lib/api'
import type { Slot } from '@/lib/weatherVerdict'
import './forecast7dList.css'

interface Props {
  days: DailyEntry[]
  /** Franja con lluvia prevista por fecha, cuando hay horas para calcularla. */
  rainWindows?: Record<string, string>
  /** La ráfaga fuerte de cada día (km/h), cuando la hay; va en la etiqueta del viento. */
  gusts?: Record<string, number>
  /** Las horas de cada día desde la hora en curso; un día sin horas no se abre. */
  hoursByDate?: Record<string, Slot[]>
  /** Hora de referencia (ms) para marcar "Ahora" en las horas. */
  nowMs?: number
  /** El día abierto (sus horas a la vista), o null. */
  openDate?: string | null
  onToggleDay?: (date: string) => void
}

/**
 * La lista "Día a día": un renglón por día con lo que importa (ícono, mínima y máxima, viento con su
 * dirección) y la lluvia solo cuando aplica. Tocar un día abre sus horas debajo de la fila.
 */
export function Forecast7dList({ days, rainWindows = {}, gusts = {}, hoursByDate = {}, nowMs = Number.NaN, openDate = null, onToggleDay }: Props) {
  const range = weekRange(days)
  return (
    <ol
      aria-label={`Pronóstico de ${days.length} días`}
      className="forecast-list divide-y"
      style={{ borderColor: 'var(--color-border)' }}
    >
      {days.map((day, index) => (
        <DayRow
          key={day.date}
          day={day}
          row={describeRow(days, index, rainWindows[day.date])}
          wind={describeWindChip(day, index > 0 ? days[index - 1] : undefined, gusts[day.date])}
          bar={tempBar(day, range)}
          showTrendNotice={isFirstTrendDay(days, index)}
          hours={hoursByDate[day.date]}
          nowMs={nowMs}
          open={openDate === day.date}
          onToggle={onToggleDay}
        />
      ))}
    </ol>
  )
}

interface DayRowProps {
  day: DailyEntry
  /** The row's texts: headline, rain note and wind (see describeRow). */
  row: RowText
  wind: WindChip | null
  bar: { left: number; width: number } | null
  /** Primer día de tendencia: el aviso va una sola vez, antes de él. */
  showTrendNotice: boolean
  hours: Slot[] | undefined
  nowMs: number
  open: boolean
  onToggle?: (date: string) => void
}

/**
 * One day. With hours it is a button that opens them under the row; without hours it is read only.
 * Reading order for a screen reader: day, sky or rain, temperatures, wind.
 */
function DayRow({ day, row, wind, bar, showTrendNotice, hours, nowMs, open, onToggle }: DayRowProps) {
  const isToday = day.day_label === 'Hoy'
  const canOpen = Boolean(onToggle) && (hours?.length ?? 0) > 0
  const hoursId = `${dayRowId(day.date)}-horas`

  const content = (
    <>
      {/* Día y fecha: con siete días seguidos "dom" y "lun" se repiten, la fecha desambigua */}
      <span className="day-row__day leading-tight">
        <span
          className={cn('block text-sm capitalize', isToday ? 'font-semibold' : 'font-medium')}
          style={{ color: isToday ? 'var(--color-primary)' : 'var(--color-foreground)' }}
        >
          {day.day_label}
        </span>
        <span className="block text-xs" style={{ color: 'var(--color-muted-foreground)' }}>
          {formatShortDate(day.date)}
        </span>
      </span>

      <span className="day-row__icon">
        <WeatherIcon code={day.icon} size={32} glow />
      </span>

      {/* El cielo en palabras lo dice el ícono a la vista; queda para el lector de pantalla */}
      {!row.rainy && row.headline !== null && <span className="sr-only">{row.headline}</span>}

      <Temps day={day} bar={bar} trend={Boolean(day.is_trend)} />

      <span className="day-row__chips flex flex-wrap items-center gap-1.5">
        {wind !== null && <WindPill wind={wind} />}
        {row.rainy && <RainPill row={row} />}
      </span>

      {canOpen && (
        <ChevronDown
          size={16}
          aria-hidden="true"
          className="day-row__chev transition-transform motion-reduce:transition-none"
          style={{ color: 'var(--color-muted-foreground)', transform: open ? 'rotate(180deg)' : 'none' }}
        />
      )}
    </>
  )

  return (
    <li
      // id y tabIndex: ancla de cada día dentro de la lista.
      id={dayRowId(day.date)}
      tabIndex={-1}
      className="scroll-mt-52 outline-none"
      style={isToday ? { background: 'rgba(200,168,75,0.06)' } : undefined}
    >
      {showTrendNotice && (
        <p className="px-4 pt-3 text-xs font-medium" style={{ color: 'var(--color-muted-foreground)' }}>
          {TREND_NOTICE}
        </p>
      )}

      {canOpen ? (
        <button
          type="button"
          onClick={() => onToggle?.(day.date)}
          aria-expanded={open}
          aria-controls={hoursId}
          className="day-row w-full text-left px-4 py-3 min-h-[44px] cursor-pointer"
        >
          {content}
        </button>
      ) : (
        <div className="day-row px-4 py-3">{content}</div>
      )}

      {canOpen && open && (
        <div id={hoursId} className="px-4 pb-3">
          <DayHours
            entries={hours ?? []}
            nowMs={nowMs}
            gustFromDeg={day.wind_dir_dominant_deg}
            uncertainAmount={describeUncertainAmount(day)}
          />
        </div>
      )}
    </li>
  )
}

/** Mínima, barra del rango de la semana y máxima; para un lector de pantalla, con su nombre. */
function Temps({ day, bar, trend }: { day: DailyEntry; bar: { left: number; width: number } | null; trend: boolean }) {
  return (
    <span className="day-row__temps flex items-center gap-2 tabular-nums leading-none whitespace-nowrap">
      <span className="sr-only">Mínima </span>
      <span className="text-sm w-8 text-right" style={{ color: 'var(--color-muted-foreground)' }}>
        {day.temp_min !== null ? `${Math.round(day.temp_min)}°` : '—'}
      </span>
      <span
        aria-hidden="true"
        className="relative flex-1 h-1.5 rounded-full min-w-12"
        style={{ background: 'var(--color-secondary)' }}
      >
        {bar && (
          <span
            className="absolute inset-y-0 rounded-full"
            style={{
              left: `${bar.left}%`,
              width: `${bar.width}%`,
              background: 'var(--color-primary)',
              // La tendencia (días 5 a 7) se dibuja más suave: puede cambiar.
              opacity: trend ? 0.5 : 1,
            }}
          />
        )}
      </span>
      <span className="sr-only">, máxima </span>
      <span className="text-lg font-bold w-9" style={{ color: 'var(--color-foreground)' }}>
        {day.temp_max !== null ? `${Math.round(day.temp_max)}°` : '—'}
      </span>
    </span>
  )
}

/** Viento: flecha hacia donde va, km/h, de dónde viene y la ráfaga fuerte si la hay. Ámbar cuando rota y aumenta.
 *  Puede partirse en dos renglones entre partes; los espacios duros mantienen cada número con su unidad. */
function WindPill({ wind }: { wind: WindChip }) {
  const color = wind.highlight ? 'var(--color-watch)' : 'var(--color-foreground)'
  return (
    <span
      className={cn('inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs', wind.highlight && 'font-medium')}
      style={{ color, border: `1px solid ${wind.highlight ? 'var(--color-watch)' : 'var(--color-border)'}` }}
    >
      {wind.deg !== null && <WindArrow deg={wind.deg} size={12} color={color} />}
      <span aria-hidden="true">{wind.label}</span>
      <span className="sr-only">{wind.spoken}</span>
    </span>
  )
}

/** Lluvia: la frase con su probabilidad y, si hay, la nota ("poca cantidad" o el horario). */
function RainPill({ row }: { row: RowText }) {
  return (
    <span
      className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium"
      style={{ color: 'var(--color-info)', background: 'rgba(90,170,216,0.12)' }}
    >
      <Droplets size={12} strokeWidth={2} aria-hidden="true" />
      <span>
        {row.headline}
        {row.rainNote !== null && ` · ${row.rainNote}`}
      </span>
    </span>
  )
}
