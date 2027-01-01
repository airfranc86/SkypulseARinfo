import type { ReactNode } from 'react'
import { WeatherIcon } from '@/components/ui/WeatherIcon'
import { useMinuteClock } from '@/hooks/useMinuteClock'
import { dayFraction, daylightHeadline, riseSetText, upSegments, type DaySegment } from '@/lib/solLuna'
import { formatClock } from '@/lib/weatherLabels'
import type { DayArcInfo, MoonPhaseInfo } from '@/lib/api'

interface Props {
  dayArc: DayArcInfo
  moonPhase: MoonPhaseInfo
}

const MOON_COLOR = '#c8d8e8'
const MUTED = { color: 'var(--color-muted-foreground)' }
const AXIS_HOURS = [0, 6, 12, 18, 24]
/** Closer than this share of the day to "now", an hour label would be written over it. */
const AXIS_GAP = 0.12

/** "2027-01-01T05:44" → "05:44". */
function clockOf(iso: string): string {
  return (iso.includes('T') ? iso.split('T')[1] : iso).slice(0, 5)
}

/** Today as a 24 h line: when the Sun and the Moon are above the horizon, and where "now" falls. */
export function DayArc({ dayArc, moonPhase }: Props) {
  const nowMs = useMinuteClock()
  const now = dayFraction(formatClock(new Date(nowMs).toISOString()) ?? '00:00')
  const sunrise = clockOf(dayArc.sunrise)
  const sunset = clockOf(dayArc.sunset)
  const moonrise = moonPhase.moonrise_label
  const moonset = moonPhase.moonset_label

  return (
    // The "Volver al inicio" bubble hides while this passes under it: the times are aligned to the right.
    <div data-scroll-bubble-guard="">
      <p className="text-xl font-bold" style={{ color: 'var(--color-foreground)' }}>
        {daylightHeadline(dayArc.daylight_label)}
      </p>
      <Lane
        icon="clear-day"
        name="Sol"
        times={riseSetText(sunrise, sunset)}
        segments={upSegments(sunrise, sunset, dayArc.is_day)}
        color="var(--color-primary)"
        now={now}
      />
      <Lane
        icon={moonPhase.icon}
        name="Luna"
        times={riseSetText(moonrise, moonset)}
        segments={upSegments(moonrise, moonset, moonPhase.is_above_horizon)}
        color={MOON_COLOR}
        now={now}
      >
        <p className="mt-2 text-sm" style={MUTED}>
          {moonPhase.name} · {Math.round(moonPhase.illumination * 100)} % iluminada
        </p>
      </Lane>
      <HourAxis now={now} />
    </div>
  )
}

interface LaneProps {
  icon: string
  name: string
  times: string
  segments: DaySegment[]
  color: string
  now: number
  children?: ReactNode
}

function Lane({ icon, name, times, segments, color, now, children }: LaneProps) {
  return (
    <div className="mt-4">
      <div className="flex flex-wrap items-center justify-between gap-x-2" style={{ color: 'var(--color-foreground)' }}>
        <span className="flex items-center gap-2 font-semibold">
          <WeatherIcon code={icon} size={24} />
          {name}
        </span>
        <span className="text-sm">{times}</span>
      </div>
      {/* The line only draws what the text above already says. */}
      <div aria-hidden="true" className="relative mt-2 h-2.5 rounded-full" style={{ background: 'var(--color-muted)' }}>
        {segments.map(([from, to]) => (
          <span
            key={from}
            className="absolute inset-y-0 rounded-full"
            style={{ left: `${from * 100}%`, width: `${(to - from) * 100}%`, background: color }}
          />
        ))}
        <span
          className="absolute -top-1 -bottom-1 w-0.5"
          style={{ left: `${now * 100}%`, background: 'var(--color-foreground)' }}
        />
      </div>
      {children}
    </div>
  )
}

function HourAxis({ now }: { now: number }) {
  return (
    <div aria-hidden="true" className="relative mt-3 h-4 text-xs" style={MUTED}>
      {AXIS_HOURS.filter((hour) => Math.abs(hour / 24 - now) > AXIS_GAP).map((hour) => (
        <AxisLabel key={hour} at={hour / 24}>
          {hour} h
        </AxisLabel>
      ))}
      <AxisLabel at={now}>
        <strong style={{ color: 'var(--color-foreground)' }}>ahora</strong>
      </AxisLabel>
    </div>
  )
}

/** Centred on its hour, without leaving the line at either end. */
function AxisLabel({ at, children }: { at: number; children: ReactNode }) {
  return (
    <span className="absolute whitespace-nowrap" style={{ left: `${at * 100}%`, transform: `translateX(-${at * 100}%)` }}>
      {children}
    </span>
  )
}
