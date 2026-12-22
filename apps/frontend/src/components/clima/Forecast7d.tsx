import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Info } from 'lucide-react'
import { cn } from '@/lib/utils'
import { DATA_PAGE_PATH } from '@/lib/siteLinks'
import { missingAnchorNotice } from '@/lib/forecastRow'
import { Forecast7dList } from './Forecast7dList'
import type { DailyEntry, ForecastModelName } from '@/lib/api'
import type { Slot } from '@/lib/weatherVerdict'

export type ForecastModel = 'gfs' | 'ecmwf' | 'consensus'

interface Props {
  days: DailyEntry[]
  badge?: ReactNode
  /** Llegó otro modelo y todavía se muestran los días del anterior. */
  refreshing?: boolean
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

const MODEL_OPTIONS: { id: ForecastModel; label: string }[] = [
  { id: 'consensus', label: 'Consenso modelos' },
  { id: 'gfs',       label: 'GFS' },
  { id: 'ecmwf',     label: 'ECMWF' },
]

const SEGMENT_BASE = 'px-3.5 py-2 min-h-[44px] rounded-md text-xs font-medium transition-colors'
const SEGMENT_ACTIVE = { background: 'var(--color-primary)', boxShadow: '0 1px 4px rgba(0,0,0,0.35)' }

/**
 * "Día a día": una sola lista de 7 días. Cada día muestra ícono, mínima y máxima y el viento con su
 * dirección; tocarlo abre sus horas. El gráfico y la tira de horas aparte ya no están: repetían lo mismo.
 */
export function Forecast7d({
  days,
  badge,
  refreshing = false,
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

      {/* Anuncia el cambio de modelo sin cambiar de pantalla */}
      <p role="status" className="px-5 pt-2 text-xs empty:hidden" style={{ color: 'var(--color-muted-foreground)' }}>
        {refreshing ? 'Actualizando…' : ''}
      </p>

      {/* Si falta el modelo de la lluvia, se dice sin nombrar modelos (FRA-336) */}
      {partialNotice && <PartialDataNote text={partialNotice} />}

      <div aria-busy={refreshing} style={{ opacity: refreshing ? 0.55 : 1 }}>
        <Forecast7dList
          days={days}
          rainWindows={rainWindows}
          gusts={gusts}
          hoursByDate={hoursByDate}
          nowMs={nowMs}
          openDate={openDate}
          onToggleDay={onToggleDay}
        />
      </div>

      {sourceLine && (
        <p className="px-5 py-3 text-xs" style={{ color: 'var(--color-muted-foreground)', borderTop: '1px solid var(--color-border)' }}>
          {sourceLine}
        </p>
      )}
    </div>
  )
}

interface ForecastModelPanelProps {
  /** El modelo elegido en el selector (responde al instante al clic). */
  selectedModel: ForecastModel
  onModelChange: (m: ForecastModel) => void
}

/** Lo que pocos necesitan: el selector de modelo y de dónde salen los datos. Va dentro de "Más detalle". */
export function ForecastModelPanel({ selectedModel, onModelChange }: ForecastModelPanelProps) {
  return (
    <div className="space-y-5">
      {/* Modelo: el consenso es el pronóstico; ver GFS o ECMWF por separado es para comparar. */}
      <section aria-labelledby="pronostico-modelo" className="space-y-2">
        <h3 id="pronostico-modelo" className="text-sm font-medium" style={{ color: 'var(--color-foreground)' }}>
          Modelo
        </h3>
        <div className="space-y-1.5">
          <h4 className="text-xs font-semibold" style={{ color: 'var(--color-foreground)' }}>
            Consenso Modelos Predictivos
          </h4>
          <p className="text-xs leading-relaxed" style={{ color: 'var(--color-muted-foreground)' }}>
            El consenso toma la temperatura del promedio de GFS y ECMWF; la lluvia, el viento y el ícono siguen a ECMWF. Los días 5 a 7 son una tendencia: la lluvia se muestra en franjas y puede cambiar.
          </p>
          <p className="text-xs leading-relaxed" style={{ color: 'var(--color-muted-foreground)' }}>
            ECMWF es el modelo europeo y, según la verificación del propio ECMWF en 101 estaciones de Argentina (2020–2024), es el que mejor acierta temperatura y viento en el país. En una medición propia de SkyPulse (14 estaciones, un año), el promedio de los dos modelos acertó mejor la temperatura máxima que ECMWF solo; por eso la temperatura es el promedio. GFS es el modelo de EE. UU. y acierta parecido en lluvia.
          </p>
        </div>
        <Segmented
          label="Modelo de pronóstico"
          options={MODEL_OPTIONS}
          selected={selectedModel}
          onSelect={onModelChange}
        />
      </section>

      {/* FRA-347: the page that explains every source, for whoever wants to learn more. */}
      <Link
        to={DATA_PAGE_PATH}
        className="inline-flex min-h-[44px] items-center text-xs underline hover:opacity-80"
        style={{ color: 'var(--color-muted-foreground)' }}
      >
        Más sobre de dónde salen los datos
      </Link>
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

interface SegmentedProps<T extends string> {
  label: string
  options: { id: T; label: string }[]
  selected: T
  onSelect: (id: T) => void
}

/** Grupo de botones exclusivos. Envuelve a otra línea en vez de recortarse con la fuente al 200 %. */
function Segmented<T extends string>({ label, options, selected, onSelect }: SegmentedProps<T>) {
  return (
    <div
      role="group"
      aria-label={label}
      className="flex flex-wrap w-fit max-w-full p-0.5 rounded-lg gap-0.5"
      style={{ background: 'var(--color-secondary)', border: '1px solid var(--color-border)' }}
    >
      {options.map(({ id, label: text }) => (
        <button
          key={id}
          type="button"
          onClick={() => onSelect(id)}
          aria-pressed={selected === id}
          className={cn(
            SEGMENT_BASE,
            selected === id
              ? 'text-[var(--color-primary-foreground)] font-semibold'
              : 'text-[var(--color-muted-foreground)] hover:text-[var(--color-foreground)]',
          )}
          style={selected === id ? SEGMENT_ACTIVE : { background: 'transparent' }}
        >
          {text}
        </button>
      ))}
    </div>
  )
}
