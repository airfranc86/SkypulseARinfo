import { useId, useState } from 'react'
import { WeatherIcon } from '@/components/ui/WeatherIcon'
import { formatNumber } from '@/lib/formato'
import type { DayArcInfo, MoonPhaseInfo } from '@/lib/api'

interface Props {
  dayArc: DayArcInfo
  moonPhase: MoonPhaseInfo
  snowLevelM: number | null
}

/** Converts a time string "HH:MM" to a display label. */
function timeLabel(iso: string): string {
  const t = iso.includes('T') ? iso.split('T')[1] : iso
  return t.slice(0, 5)
}

// Arc geometry (SVG viewBox 0 0 200 140): a semicircle from left to right through the top.
const CX = 100
const CY = 100
const R = 85

/** The point of the arc at `pct` (0 = sunrise side, 1 = sunset side), clamped to the arc: 180° → 0°, through the top. */
function pointOnArc(pct: number): { x: number; y: number } {
  const clamped = Math.max(0, Math.min(1, pct))
  const angleRad = ((180 - clamped * 180) * Math.PI) / 180
  return { x: CX + R * Math.cos(angleRad), y: CY - R * Math.sin(angleRad) }
}

export function DayArc({ dayArc, moonPhase, snowLevelM }: Props) {
  return (
    <div
      className="rounded-2xl p-5"
      style={{ background: 'var(--color-card)', border: '1px solid var(--color-border)' }}
    >
      <ArcSvg dayArc={dayArc} moonPhase={moonPhase} />
      <DayArcFooter moonPhase={moonPhase} snowLevelM={snowLevelM} />
    </div>
  )
}

function ArcSvg({ dayArc, moonPhase }: Pick<Props, 'dayArc' | 'moonPhase'>) {
  // Unique gradient ID to avoid SVG ID collisions when multiple instances render
  const uid = useId()
  const gradId = `arcGrad-${uid.replace(/:/g, '')}`

  const sun = pointOnArc(dayArc.current_position_pct)
  const isAfterSunset = dayArc.current_position_pct > 1
  // The moon is only drawn above the horizon and with a calculated position.
  const moon = moonPhase.is_above_horizon && moonPhase.position_pct != null ? pointOnArc(moonPhase.position_pct) : null

  return (
    <svg viewBox="0 0 200 140" className="w-full" style={{ maxHeight: '154px' }}>
      <ArcGradient id={gradId} />

      {/* Track */}
      <path d={ARC_PATH} fill="none" stroke="rgba(200,168,75,0.15)" strokeWidth="3" strokeLinecap="round" />

      {/* Progress arc: up to the sun, or the whole arc faded once it has set */}
      {isAfterSunset ? (
        <ProgressArc gradId={gradId} d={ARC_PATH} faded />
      ) : (
        <ProgressArc gradId={gradId} d={`M ${CX - R} ${CY} A ${R} ${R} 0 0 1 ${sun.x} ${sun.y}`} />
      )}

      {!isAfterSunset && <SunDot x={sun.x} y={sun.y} />}
      {moon && <MoonDot x={moon.x} y={moon.y} />}
      <ArcLabels dayArc={dayArc} />
    </svg>
  )
}

/** The semicircle from the left end to the right end, through the top. */
const ARC_PATH = `M ${CX - R} ${CY} A ${R} ${R} 0 0 1 ${CX + R} ${CY}`

function ArcGradient({ id }: { id: string }) {
  return (
    <defs>
      <linearGradient id={id} x1="0%" y1="0%" x2="100%" y2="0%">
        <stop offset="0%" stopColor="#f0a030" stopOpacity="0.3" />
        <stop offset="50%" stopColor="#c8a84b" stopOpacity="0.7" />
        <stop offset="100%" stopColor="#f0a030" stopOpacity="0.3" />
      </linearGradient>
    </defs>
  )
}

function ProgressArc({ gradId, d, faded = false }: { gradId: string; d: string; faded?: boolean }) {
  return (
    <path
      d={d}
      fill="none"
      stroke={`url(#${gradId})`}
      strokeWidth="3"
      strokeLinecap="round"
      strokeOpacity={faded ? '0.4' : undefined}
    />
  )
}

function SunDot({ x, y }: { x: number; y: number }) {
  return (
    <>
      <circle cx={x} cy={y} r="8" fill="#f0a030" opacity="0.25" />
      <circle cx={x} cy={y} r="5" fill="#f0a030" />
    </>
  )
}

function MoonDot({ x, y }: { x: number; y: number }) {
  return (
    <>
      <circle cx={x} cy={y} r="7" fill="rgba(200,210,230,0.12)" />
      <circle cx={x} cy={y} r="4" fill="#c8d8e8" opacity="0.85" />
    </>
  )
}

function ArcLabels({ dayArc }: Pick<Props, 'dayArc'>) {
  return (
    <>
      {/* Sunrise label */}
      <text x={CX - R + 2} y={CY + 12} fontSize="11" fill="var(--color-muted-foreground)" textAnchor="start">
        {timeLabel(dayArc.sunrise)}
      </text>

      {/* Sunset label */}
      <text x={CX + R - 2} y={CY + 12} fontSize="11" fill="var(--color-muted-foreground)" textAnchor="end">
        {timeLabel(dayArc.sunset)}
      </text>

      {/* Daylight label centered, en su propia línea: "Quedan 10h 26m de luz" mide ~120 unidades y,
          a la altura de las horas de salida y puesta, se pisaba con ellas. */}
      <text x={CX} y={CY + 28} fontSize="11" fill="var(--color-muted-foreground)" textAnchor="middle">
        {dayArc.daylight_label}
      </text>
    </>
  )
}

const SNOW_LEVEL_HELP =
  'Cota de nieve: altura aproximada sobre el nivel del mar a partir de la cual puede nevar. Por debajo de este nivel la precipitación cae como lluvia.'

/** Footer: moon phase and, when there is one, the snow level. */
function DayArcFooter({ moonPhase, snowLevelM }: Pick<Props, 'moonPhase' | 'snowLevelM'>) {
  // The snow level help opens on tap or keyboard: a `title` tooltip needs a hover, which a phone does not have.
  const [helpOpen, setHelpOpen] = useState(false)
  const helpId = useId()

  return (
    <>
      <div className="mt-3 flex items-center justify-between text-sm">
        <div className="flex items-center gap-2">
          <WeatherIcon code={moonPhase.icon} size={24} />
          <span style={{ color: 'var(--color-muted-foreground)' }}>
            {moonPhase.name}
          </span>
          <span
            className="text-xs px-1.5 py-0.5 rounded-full"
            style={{ background: 'rgba(200,168,75,0.08)', color: 'var(--color-primary)' }}
          >
            {Math.round(moonPhase.illumination * 100)}%
          </span>
        </div>

        {snowLevelM !== null && (
          <SnowLevel
            snowLevelM={snowLevelM}
            helpOpen={helpOpen}
            helpId={helpId}
            onToggleHelp={() => setHelpOpen((open) => !open)}
          />
        )}
      </div>
      {snowLevelM !== null && helpOpen && (
        <p id={helpId} className="mt-2 text-xs" style={{ color: 'var(--color-muted-foreground)' }}>
          {SNOW_LEVEL_HELP}
        </p>
      )}
    </>
  )
}

interface SnowLevelProps {
  snowLevelM: number
  helpOpen: boolean
  helpId: string
  onToggleHelp: () => void
}

function SnowLevel({ snowLevelM, helpOpen, helpId, onToggleHelp }: SnowLevelProps) {
  return (
    <div className="flex items-center gap-1.5">
      <span>❄️</span>
      <span className="text-xs" style={{ color: 'var(--color-muted-foreground)' }}>
        Cota {formatNumber(snowLevelM)} m
      </span>
      <button
        type="button"
        onClick={onToggleHelp}
        title={SNOW_LEVEL_HELP}
        // The "Volver al inicio" bubble hides while this passes under it (it covered the "?" on a phone).
        data-scroll-bubble-guard=""
        aria-label="¿Qué es la cota de nieve?"
        aria-expanded={helpOpen}
        aria-controls={helpOpen ? helpId : undefined}
        className="inline-flex shrink-0 items-center justify-center rounded-full text-xs font-bold cursor-help select-none"
        style={{
          width: '24px', height: '24px',
          background: 'rgba(200,168,75,0.15)',
          color: 'var(--color-primary)',
          border: '1px solid rgba(200,168,75,0.3)',
        }}
      >
        ?
      </button>
    </div>
  )
}
