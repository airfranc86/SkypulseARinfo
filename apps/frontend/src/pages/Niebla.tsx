import { useEffect, useState, type ComponentType } from 'react'
import { Eye, Wind, Waves, Mountain, Snowflake, Droplets, Sun, ChevronDown } from 'lucide-react'
import { FadeContent } from '@/components/animated/FadeContent'
import { useNiebla } from '@/hooks/useWeather'
import { formatNumber } from '@/lib/formato'
import { api } from '@/lib/api'
import type { NieblaResponse } from '@/lib/api'
import { FOG_SCALE, normalizeFogColor } from '@/lib/fogScale'
import { NIEBLA_LEYENDA } from '@/lib/nieblaLeyenda'
import { GRAFICO_GAP_PX, HORA_FONT_PX, anchoMedido, etiquetasHoraVisibles } from '@/lib/nieblaHoras'
import type { LocationState } from '@/hooks/useLocation'
import { PageHeader } from '@/components/ui/PageHeader'
import { ErrorMessage } from '@/components/ui/ErrorMessage'
import { ColdStartNotice, LoadError } from '@/components/ui/LoadError'
import { isWaitingForColdStart } from '@/lib/loadError'
import { HourlyAccessibleList } from '@/components/ui/HourlyAccessibleList'
import { FogText } from '@/components/animated/FogText'

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

interface Props {
  location: LocationState | null
}

type FogCategory = 'radiation' | 'advection' | 'sea' | 'valley' | 'freezing' | 'steam'

interface FogType {
  id: FogCategory
  name: string
  subtitle: string
  when: string
  where: string
  danger: 'low' | 'medium' | 'high'
  dangerLabel: string
  description: string
  tip: string
  Icon: ComponentType<{ size?: number; color?: string; strokeWidth?: number }>
}

// ---------------------------------------------------------------------------
// Catalog data
// ---------------------------------------------------------------------------

const FOG_TYPES: FogType[] = [
  {
    id: 'radiation',
    name: 'Niebla de radiación',
    subtitle: 'La más común en Argentina',
    when: 'Noches despejadas, invierno y otoño',
    where: 'Pampa húmeda, valles, zonas rurales',
    danger: 'medium',
    dangerLabel: 'Visibilidad reducida al amanecer',
    description: 'El suelo enfría el aire cercano durante la noche y condensa el vapor de agua. Se forma entre medianoche y el amanecer y desaparece con el sol. La más frecuente en las llanuras argentinas.',
    tip: 'Esperá 2–3 horas después del amanecer — el sol la disipa rápidamente.',
    Icon: Sun,
  },
  {
    id: 'advection',
    name: 'Niebla de advección',
    subtitle: 'Aire cálido sobre superficie fría',
    when: 'Todo el año, especialmente en costa atlántica',
    where: 'Costa bonaerense, Delta del Paraná',
    danger: 'high',
    dangerLabel: 'Puede durar días enteros',
    description: 'Masa de aire cálido y húmedo que se desplaza sobre una superficie más fría (agua o tierra). A diferencia de la radiación, no desaparece con el sol y puede cubrir grandes áreas por días.',
    tip: 'Si hay viento del noreste con temperatura superior a la media: esperá niebla persistente.',
    Icon: Wind,
  },
  {
    id: 'sea',
    name: 'Neblina costera',
    subtitle: 'Gotas de agua en suspensión · sobre todo en costas',
    when: 'Primavera y verano, vientos del E-SE',
    where: 'Buenos Aires, Montevideo, costa rioplatense',
    danger: 'medium',
    dangerLabel: 'Visibilidad 1–5 km',
    description: 'En Argentina neblina y bruma son lo mismo (BR en los METAR): visibilidad de 1 a 5 km por gotitas de agua en suspensión. Se forma sobre todo en zonas costeras y sobre el Río de la Plata, y el aire aparece opaco o blanquecino. No la confundas con la bruma seca (HZ en los METAR), que la causan polvo, humo o contaminación con aire seco: ahí el aire está seco y no hay gotitas.',
    tip: 'En costa: si el horizonte marino se ve blanquecino sin nubes, es neblina. Si no podés ver a 1 km, ya es niebla.',
    Icon: Waves,
  },
  {
    id: 'valley',
    name: 'Niebla de ladera y valle',
    subtitle: 'Atrapada entre montañas',
    when: 'Noches calmas, cuencas cerradas',
    where: 'Mendoza, Salta, Jujuy, precordillera',
    danger: 'medium',
    dangerLabel: 'Persistente en zonas encajonadas',
    description: 'El aire frío y pesado escurre ladera abajo y se acumula en los valles. Los pasos de montaña y rutas de altura pueden tener niebla intensa mientras en la cumbre el cielo está despejado.',
    tip: 'En rutas de montaña: si la temperatura baja 5°C en menos de una hora, reducí velocidad.',
    Icon: Mountain,
  },
  {
    id: 'freezing',
    name: 'Niebla con escarcha',
    subtitle: 'Peligro en ruta y aeropuertos',
    when: 'Invierno, temperaturas bajo cero',
    where: 'Patagonia, puna, noches de helada',
    danger: 'high',
    dangerLabel: 'WMO código 48 — peligro grave',
    description: 'Niebla en la que las gotitas se congelan al contacto con superficies. Crea una capa de hielo invisible en el asfalto, alas de avión y tendidos eléctricos. La más peligrosa de todas.',
    tip: 'Si hay niebla + temperatura bajo 0°C: no salgas en auto. Las rutas están como espejo.',
    Icon: Snowflake,
  },
  {
    id: 'steam',
    name: 'Humo de mar (vapor de agua)',
    subtitle: 'Curiosidad térmica',
    when: 'Invierno muy frío con superficie de agua tibia',
    where: 'Lagos patagónicos, Litoral húmedo',
    danger: 'low',
    dangerLabel: 'Efecto visual, baja peligrosidad',
    description: 'Columnas de vapor que suben de la superficie del agua cuando el aire está mucho más frío. El agua "humea" como si estuviera hirviendo. Espectacular en los lagos patagónicos en invierno.',
    tip: 'Fenómeno efímero y localizado — la visibilidad mejora a solo metros de la orilla.',
    Icon: Droplets,
  },
]

const DANGER_COLORS = {
  low:    { color: '#3ecf7a', bg: 'rgba(62,207,122,.09)',  border: 'rgba(62,207,122,.25)'  },
  medium: { color: '#f0a030', bg: 'rgba(240,160,48,.09)',  border: 'rgba(240,160,48,.28)'  },
  high:   { color: '#f06b5a', bg: 'rgba(224,85,69,.09)',   border: 'rgba(224,85,69,.28)'   },
}

// ---------------------------------------------------------------------------
// Visibility scale — official METAR/SMN, 4 levels: see src/lib/fogScale.ts
// ---------------------------------------------------------------------------

// ---------------------------------------------------------------------------
// Visibility utils
// ---------------------------------------------------------------------------

function visibilityKm(m: number | null): string {
  if (m == null) return '—'
  if (m >= 10_000) return '>10 km'
  if (m >= 1000) return `${formatNumber(m / 1000, 1)} km`
  return `${Math.round(m)} m`
}

/** 0–10 km range → 0–1 fraction capped at 1 */
function visibilityFraction(m: number | null): number {
  if (m == null) return 0
  return Math.min(m / 10_000, 1)
}

/** Marcas de la escala del gauge — mismos puntos (0/2/5/10 km) que antes,
 *  ahora posicionados proporcionalmente sobre la escala lineal de 0–10 km. */
const SCALE_MARKS = [
  { km: 0,  label: '0' },
  { km: 2,  label: '2 km' },
  { km: 5,  label: '5 km' },
  { km: 10, label: '10 km' },
] as const

// ---------------------------------------------------------------------------
// Sub-components
// ---------------------------------------------------------------------------

type PillStatus = 'loading' | 'ok' | 'error'

interface SourcePillProps {
  status: PillStatus
  source?: string | null
  stationName?: string | null
  distanceKm?: number | null
}

/** Source indicator showing the METAR station or the SkyPulse numerical estimate depending on data source. */
function SourcePill({ status, source, stationName, distanceKm }: SourcePillProps) {
  const color =
    status === 'ok'    ? '#3ecf7a' :
    status === 'error' ? '#f06b5a' :
    'var(--color-muted-foreground)'

  const isMetar = source === 'metar'
  const label = isMetar
    ? `METAR · ${stationName ?? ''}${distanceKm != null ? ` · ${Math.round(distanceKm)} km` : ''}`
    : 'Estimación de SkyPulse'

  return (
    <span
      title={isMetar ? 'Visibilidad medida en aeropuerto más cercano (dato real)' : 'Estimación numérica de SkyPulse'}
      className="rounded-full"
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: '5px',
        fontSize: '12px',
        fontWeight: 500,
        color,
        background: status === 'loading'
          ? 'rgba(255,255,255,.06)'
          : `${color}14`,
        border: `1px solid ${status === 'loading' ? 'var(--color-border)' : `${color}35`}`,
        padding: '2px 9px 2px 6px',
        whiteSpace: 'nowrap',
      }}
    >
      <span
        aria-hidden="true"
        className="rounded-full"
        style={{
          width: '6px',
          height: '6px',
          background: color,
          display: 'inline-block',
          flexShrink: 0,
        }}
      />
      {label}
    </span>
  )
}

function FogCard({ fog }: { fog: FogType }) {
  const d = DANGER_COLORS[fog.danger]
  return (
    <article
      className="rounded-2xl"
      style={{
        background: 'var(--color-card)',
        border: '1px solid var(--color-border)',
        padding: '20px',
        display: 'flex',
        flexDirection: 'column',
        gap: '12px',
      }}
    >
      {/* Icon + title row */}
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'flex-start', gap: '12px' }}>
        <div
          className="rounded-[10px]"
          style={{
            width: '40px',
            height: '40px',
            background: `${d.color}12`,
            border: `1px solid ${d.color}30`,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            flexShrink: 0,
          }}
        >
          <fog.Icon size={20} color={d.color} strokeWidth={1.5} />
        </div>
        <div style={{ flex: '1 1 11rem', minWidth: 0 }}>
          <h3
            style={{
              margin: 0,
              fontSize: '15px',
              fontWeight: 600,
              color: 'var(--color-foreground)',
              fontFamily: 'var(--font-serif)',
            }}
          >
            {fog.name}
          </h3>
          <p
            style={{
              margin: '2px 0 0',
              fontSize: '12px',
              color: 'var(--color-muted-foreground)',
            }}
          >
            {fog.subtitle}
          </p>
        </div>
        {/* Danger badge */}
        <span
          className="rounded-md"
          style={{
            flexShrink: 0,
            fontSize: '12px',
            fontWeight: 600,
            color: d.color,
            background: d.bg,
            border: `1px solid ${d.border}`,
            padding: '3px 7px',
            whiteSpace: 'nowrap',
          }}
        >
          {fog.dangerLabel}
        </span>
      </div>

      {/* Description */}
      <p
        style={{
          margin: 0,
          fontSize: '13px',
          lineHeight: 1.6,
          color: 'var(--color-muted-foreground)',
        }}
      >
        {fog.description}
      </p>

      {/* When / Where pills */}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
        <span
          className="rounded-[20px]"
          style={{
            fontSize: '12px',
            color: 'var(--color-muted-foreground)',
            background: 'rgba(255,255,255,.04)',
            border: '1px solid var(--color-border)',
            padding: '3px 9px',
          }}
        >
          🗓️ {fog.when}
        </span>
        <span
          className="rounded-[20px]"
          style={{
            fontSize: '12px',
            color: 'var(--color-muted-foreground)',
            background: 'rgba(255,255,255,.04)',
            border: '1px solid var(--color-border)',
            padding: '3px 9px',
          }}
        >
          📍 {fog.where}
        </span>
      </div>

      {/* Tip */}
      <div
        className="rounded-[10px]"
        style={{
          fontSize: '12px',
          color: 'var(--color-foreground)',
          background: 'rgba(255,255,255,.03)',
          border: '1px solid var(--color-border)',
          padding: '10px 12px',
        }}
      >
        <span style={{ color: '#c8a84b', fontWeight: 600 }}>Tip:</span>{' '}
        {fog.tip}
      </div>
    </article>
  )
}

/** Horizontal visibility gauge with label */
function VisibilityMeter({
  visibilityM,
  fogLabel,
  fogColor,
}: {
  visibilityM: number | null
  fogLabel: string
  fogColor: string
}) {
  const fraction = visibilityFraction(visibilityM)
  const kmLabel  = visibilityKm(visibilityM)

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
      {/* Value row */}
      <div style={{ display: 'flex', alignItems: 'baseline', gap: '10px' }}>
        <span
          style={{
            fontSize: '32px',
            fontWeight: 700,
            fontFamily: 'var(--font-mono, monospace)',
            color: fogColor,
            lineHeight: 1,
          }}
        >
          {kmLabel}
        </span>
        <span
          className="rounded-lg"
          style={{
            fontSize: '13px',
            fontWeight: 600,
            color: 'var(--color-foreground)',
            background: `${fogColor}18`,
            border: `1px solid ${fogColor}40`,
            padding: '3px 9px',
          }}
        >
          {fogLabel}
        </span>
      </div>

      {/* Bar track */}
      <div
        className="rounded-full"
        style={{
          position: 'relative',
          height: '8px',
          background: 'rgba(255,255,255,.07)',
          overflow: 'hidden',
        }}
        role="meter"
        aria-valuenow={visibilityM ?? 0}
        aria-valuemin={0}
        aria-valuemax={10000}
        aria-label={`Visibilidad actual: ${kmLabel}`}
      >
        <div
          className="rounded-full"
          style={{
            position: 'absolute',
            left: 0,
            top: 0,
            height: '100%',
            width: `${fraction * 100}%`,
            background: fogColor,
            transition: 'width 0.8s ease',
          }}
        />
      </div>

      {/* Scale labels — posicionadas según su valor real en la escala lineal 0–10 km,
          para que coincidan visualmente con el punto que marcan en la barra de arriba */}
      <div style={{ position: 'relative', height: '14px', fontSize: '12px', color: 'var(--color-muted-foreground)' }}>
        {SCALE_MARKS.map(({ km, label }, i) => {
          const pct = (km / 10) * 100
          const align = i === 0 ? 'left' : i === SCALE_MARKS.length - 1 ? 'right' : 'center'
          const translateX = i === 0 ? '0%' : i === SCALE_MARKS.length - 1 ? '-100%' : '-50%'
          return (
            <span
              key={label}
              style={{
                position: 'absolute',
                left: `${pct}%`,
                transform: `translateX(${translateX})`,
                textAlign: align,
                whiteSpace: 'nowrap',
              }}
            >
              {label}
            </span>
          )
        })}
      </div>
    </div>
  )
}

// Human-readable labels for hourly data sources
const HOURLY_SOURCE_LABEL: Record<string, string> = {
  taf:                  'TAF · Aviación',
  openmeteo_inference:  'Estimación',
  openmeteo:            'Pronóstico numérico',
}

/** Alpha suffix of the bar fill; the legend swatches use the same one so both look identical. */
const BAR_ALPHA = 'bb'

/**
 * Width of an element, kept up to date with a ResizeObserver; null until the first measure.
 * The element is state (callback ref), so the observer attaches whenever the node mounts,
 * even if it appears after the first render (e.g. the hourly data arrives later).
 */
function useAnchoElemento() {
  const [el, setEl] = useState<HTMLDivElement | null>(null)
  const [ancho, setAncho] = useState<number | null>(null)

  useEffect(() => {
    if (!el || typeof ResizeObserver === 'undefined') return
    // ResizeObserver also reports the first size right after observe().
    const observer = new ResizeObserver(entries => {
      const entry = entries[entries.length - 1]
      if (entry) setAncho(anchoMedido(entry.contentRect.width))
    })
    observer.observe(el)
    return () => observer.disconnect()
  }, [el])

  return [setEl, ancho] as const
}

/** 12-hour visibility timeline bars */
function VisibilityTimeline({
  slots,
  hourlySource,
}: {
  slots: NieblaResponse['hourly']
  hourlySource?: string | null
}) {
  const [barrasRef, anchoGrafico] = useAnchoElemento()

  if (!slots.length) return null

  const maxM    = 10_000
  const CHART_H = 80 // px — chart area height (labels rendered outside)
  const BAR_MIN = 6  // minimum bar height in px (same as max(..., 6) below)
  const BAR_PAD = 8  // base offset so 0-visibility bar is still visible

  return (
    <div>
      {/* Header: title + hourly source badge */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '12px' }}>
        <h3
          style={{
            margin: 0,
            fontSize: '13px',
            fontWeight: 600,
            color: 'var(--color-muted-foreground)',
            textTransform: 'uppercase',
            letterSpacing: '.05em',
          }}
        >
          Próximas 12 h
        </h3>
        {hourlySource && (
          <span
            title={
              hourlySource === 'taf'
                ? 'Pronóstico emitido por meteorólogos de aviación (TAF)'
                : hourlySource === 'openmeteo_inference'
                ? 'Estimado a partir de humedad, rocío y viento'
                : 'Pronóstico numérico'
            }
            className="rounded-[20px]"
            style={{
              fontSize: '12px',
              fontWeight: 500,
              color: hourlySource === 'taf' ? '#3ecf7a' : 'var(--color-muted-foreground)',
              background: hourlySource === 'taf' ? 'rgba(62,207,122,.08)' : 'rgba(255,255,255,.04)',
              border: `1px solid ${hourlySource === 'taf' ? 'rgba(62,207,122,.3)' : 'var(--color-border)'}`,
              padding: '2px 8px',
              whiteSpace: 'nowrap',
            }}
          >
            {HOURLY_SOURCE_LABEL[hourlySource] ?? hourlySource}
          </span>
        )}
      </div>

      <HourlyAccessibleList
        label="Visibilidad por hora, próximas 12 horas"
        items={slots.map(s => ({ hourLabel: s.hour_label, description: `${visibilityKm(s.visibility_m)}, ${s.fog_label}` }))}
      />

      {/* ── Chart area: bars + reference line ── */}
      <div
        ref={barrasRef}
        style={{
          position: 'relative',
          height: `${CHART_H}px`,
          display: 'flex',
          alignItems: 'flex-end',
          gap: `${GRAFICO_GAP_PX}px`,
        }}
        role="img"
        aria-label="Pronóstico de visibilidad para las próximas 12 horas"
      >
        {/* Bars — rendered first so reference line paints on top */}
        {slots.map((s) => {
          const barH = Math.max(
            ((s.visibility_m ?? 0) / maxM) * (CHART_H - BAR_PAD) + BAR_PAD,
            BAR_MIN,
          )
          return (
            <div
              key={s.hour_label}
              title={`${s.hour_label}: ${visibilityKm(s.visibility_m)} — ${s.fog_label}`}
              style={{
                flex: 1,
                height: `${barH}px`,
                background: `${s.fog_color}${BAR_ALPHA}`,
                borderRadius: '4px 4px 2px 2px',
                transition: 'height 0.5s ease',
                cursor: 'default',
              }}
            />
          )
        })}

      </div>

      {/* ── Hour labels — misma grilla que las barras (columnas iguales, mismo gap): nunca más anchas que el gráfico.
          Si una hora no entra en una barra, se muestra una de cada dos y ocupa dos columnas. ── */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: `repeat(${slots.length}, minmax(0, 1fr))`,
          gap: `${GRAFICO_GAP_PX}px`,
          marginTop: '4px',
        }}
      >
        {etiquetasHoraVisibles({
          cantidad: slots.length,
          anchoPx: anchoGrafico,
          fontPx: HORA_FONT_PX,
          largoEtiqueta: Math.max(...slots.map(s => s.hour_label.length)),
        }).map(({ indice, columnas }) => (
          <span
            key={slots[indice].hour_label}
            style={{
              gridColumn: `${indice + 1} / span ${columnas}`,
              gridRow: 1,
              textAlign: columnas > 1 ? 'left' : 'center',
              fontSize: `${HORA_FONT_PX}px`,
              lineHeight: 1.3,
              color: 'var(--color-muted-foreground)',
            }}
          >
            {slots[indice].hour_label}
          </span>
        ))}
      </div>

      {/* ── Color legend — reemplaza el texto de 7 px sobre cada barra; color + nombre + rango ── */}
      <ul
        aria-label="Leyenda de colores de la visibilidad"
        style={{
          listStyle: 'none',
          margin: '12px 0 0',
          padding: 0,
          display: 'flex',
          flexWrap: 'wrap',
          gap: '6px 16px',
        }}
      >
        {NIEBLA_LEYENDA.map(({ label, rango, color }) => (
          <li
            key={label}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '6px',
              fontSize: '12px',
              lineHeight: 1.3,
              color: 'var(--color-muted-foreground)',
            }}
          >
            <span
              aria-hidden="true"
              style={{
                width: '12px',
                height: '12px',
                flexShrink: 0,
                borderRadius: '3px',
                background: `${color}${BAR_ALPHA}`,
              }}
            />
            <span>
              <span style={{ fontWeight: 600, color: 'var(--color-foreground)' }}>{label}</span>
              {' '}
              {rango}
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

/** Live visibility block — shown only when location is available */
function VisibilityBlock({ location }: { location: { lat: number; lon: number } }) {
  const { data, isFetching, error, refetch, failureCount, failureReason } = useNiebla(location.lat, location.lon)
  // While the cold-start retries run there is a waiting notice instead of an error; during
  // any other load (first one or a manual "Reintentar") the skeleton, and the error only
  // once the query stopped fetching (FRA-340).
  const waitingColdStart = isWaitingForColdStart({ hasData: Boolean(data), isFetching, failureCount, failureReason })
  const showSkeleton = !data && isFetching && !waitingColdStart
  const showError = Boolean(error) && !isFetching

  return (
    <section
      className="rounded-[20px]"
      style={{
        background: 'var(--color-card)',
        border: '1px solid var(--color-border)',
        padding: '24px',
        display: 'flex',
        flexDirection: 'column',
        gap: '24px',
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
        <Eye size={20} color="var(--color-muted-foreground)" strokeWidth={1.5} />
        <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '8px' }}>
          <h2
            style={{
              margin: 0,
              fontSize: '15px',
              fontWeight: 700,
              color: 'var(--color-foreground)',
            }}
          >
            Visibilidad actual
          </h2>
          <SourcePill
            status={showError ? 'error' : data ? 'ok' : 'loading'}
            source={data?.source}
            stationName={data?.metar_station_name}
            distanceKm={data?.metar_distance_km}
          />
        </div>
      </div>

      {showSkeleton && (
        <div
          className="rounded-[10px]"
          style={{
            height: '80px',
            background: 'rgba(255,255,255,.04)',
            animation: 'pulse 1.5s ease-in-out infinite',
          }}
        />
      )}

      {waitingColdStart && <ColdStartNotice />}

      {showError && <LoadError error={error} onRetry={() => { void refetch() }} />}

      {data && (
        <>
          <VisibilityMeter
            visibilityM={data.visibility_m}
            fogLabel={data.fog_label}
            fogColor={normalizeFogColor(data.fog_color)}
          />
          <VisibilityTimeline
            slots={data.hourly.map(h => ({ ...h, fog_color: normalizeFogColor(h.fog_color) }))}
            hourlySource={data.hourly_source}
          />
        </>
      )}
    </section>
  )
}

// ---------------------------------------------------------------------------
// TAF expandible — código aeronáutico crudo, a demanda (ahorra cuota CheckWX)
// ---------------------------------------------------------------------------

/** Tarjeta colapsada por defecto: el TAF crudo solo se consulta al expandir,
 *  para no quemar la cuota diaria de CheckWX (198 de 200 consultas/día). */
function TafExpandCard({ location }: { location: { lat: number; lon: number } }) {
  const { data } = useNiebla(location.lat, location.lon)
  const icao = data?.metar_station
  const stationName = data?.metar_station_name

  const [expanded, setExpanded] = useState(false)
  const [taf, setTaf] = useState<string | null>(null)
  const [status, setStatus] = useState<'idle' | 'loading' | 'error' | 'ok'>('idle')

  if (!icao) return null

  const handleToggle = () => {
    const next = !expanded
    setExpanded(next)
    if (next && status === 'idle') {
      setStatus('loading')
      api.tafRaw(icao)
        .then(res => {
          const entry = res.data?.[0]
          const rawText = typeof entry === 'string' ? entry : entry?.raw_text
          if (rawText) { setTaf(rawText); setStatus('ok') }
          else setStatus('error')
        })
        .catch(() => setStatus('error'))
    }
  }

  return (
    <section
      className="rounded-2xl"
      style={{
        background: 'var(--color-card)',
        border: '1px solid var(--color-border)',
        padding: '20px',
      }}
    >
      <button
        onClick={handleToggle}
        aria-expanded={expanded}
        style={{
          width: '100%',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '12px',
          background: 'transparent',
          border: 'none',
          padding: 0,
          cursor: 'pointer',
          textAlign: 'left',
        }}
      >
        <span>
          <span
            style={{
              display: 'block',
              fontSize: '12px',
              fontWeight: 600,
              color: 'var(--color-muted-foreground)',
              textTransform: 'uppercase',
              letterSpacing: '.08em',
            }}
          >
            TAF — código aeronáutico
          </span>
          <span style={{ display: 'block', marginTop: '4px', fontSize: '12px', color: 'var(--color-muted-foreground)' }}>
            Pronóstico crudo de {stationName ?? icao} — se consulta solo al expandir
          </span>
        </span>
        <ChevronDown
          size={18}
          strokeWidth={1.5}
          style={{
            color: 'var(--color-muted-foreground)',
            flexShrink: 0,
            transform: expanded ? 'rotate(180deg)' : 'none',
            transition: 'transform 0.2s ease',
          }}
        />
      </button>

      {expanded && (
        <div style={{ marginTop: '16px' }}>
          {status === 'loading' && (
            <div
              className="rounded-[10px]"
              style={{ height: '90px', background: 'rgba(255,255,255,.04)', animation: 'pulse 1.5s ease-in-out infinite' }}
            />
          )}
          {status === 'error' && (
            <ErrorMessage message="No se pudo obtener el TAF en este momento." />
          )}
          {status === 'ok' && taf && (
            <div
              className="rounded-md px-5 py-4 overflow-x-auto text-sm leading-[1.8]"
              style={{ fontFamily: 'monospace', color: '#c8e6ff', background: '#020810', border: '1px solid var(--color-border)' }}
            >
              {taf}
            </div>
          )}
        </div>
      )}
    </section>
  )
}

// ---------------------------------------------------------------------------
// Page skeleton
// ---------------------------------------------------------------------------

function PageSkeleton() {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      {[...Array(3)].map((_, i) => (
        <div
          key={i}
          className="rounded-2xl"
          style={{
            height: '140px',
            background: 'rgba(255,255,255,.04)',
            animation: 'pulse 1.5s ease-in-out infinite',
          }}
        />
      ))}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------

export function Niebla({ location }: Props) {
  if (!location) return <PageSkeleton />

  return (
    <FadeContent>
      <div style={{ display: 'flex', flexDirection: 'column', gap: '32px' }}>

        {/* ── Header ────────────────────────────────────────────────────── */}
        <PageHeader
          titleNode={<FogText text="Niebla y neblina" fontSize="1.5rem" />}
          icon={<Eye size={32} style={{ color: '#90aabb' }} />}
          title="Niebla y neblina"
          subtitle={location.label}
          accentColor="#90aabb"
        />

        {/* ── Live visibility (only if location) ──────────────────────── */}
        <VisibilityBlock location={location} />

        {/* ── Visibility scale reference ───────────────────────────────── */}
        <section
          className="rounded-2xl"
          style={{
            background: 'var(--color-card)',
            border: '1px solid var(--color-border)',
            padding: '20px',
          }}
        >
          <h2
            style={{
              margin: '0 0 16px',
              fontSize: '12px',
              fontWeight: 600,
              color: 'var(--color-muted-foreground)',
              textTransform: 'uppercase',
              letterSpacing: '.08em',
            }}
          >
            Escala de visibilidad (peor → mejor)
          </h2>

          {/* Segmented bar — colores en contexto, el ojo distingue mejor con adyacentes */}
          <div style={{ display: 'flex', gap: '3px', marginBottom: '8px' }}>
            {FOG_SCALE.map(({ label, color }) => (
              <div
                key={label}
                title={label}
                className="rounded-full"
                style={{
                  flex: 1,
                  height: '10px',
                  background: color,
                }}
              />
            ))}
          </div>

          {/* Column labels — nombre + rango debajo de cada segmento */}
          <div style={{ display: 'flex', gap: '3px' }}>
            {FOG_SCALE.map(({ label, range, note }) => (
              <div
                key={label}
                style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '2px' }}
              >
                <span
                  style={{
                    fontSize: '12px',
                    fontWeight: 700,
                    color: 'var(--color-foreground)',
                    textAlign: 'center',
                    lineHeight: 1.2,
                    whiteSpace: 'nowrap',
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    maxWidth: '100%',
                  }}
                >
                  {label}
                </span>
                <span
                  style={{
                    fontSize: '12px',
                    color: 'var(--color-muted-foreground)',
                    textAlign: 'center',
                    lineHeight: 1.2,
                    whiteSpace: 'nowrap',
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    maxWidth: '100%',
                  }}
                >
                  {range}
                </span>
                {note && (
                  <span
                    style={{
                      fontSize: '12px',
                      color: 'var(--color-muted-foreground)',
                      textAlign: 'center',
                      lineHeight: 1.2,
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      maxWidth: '100%',
                    }}
                  >
                    {note}
                  </span>
                )}
              </div>
            ))}
          </div>
        </section>

        {/* ── TAF crudo a demanda ──────────────────────────────────────── */}
        <TafExpandCard location={location} />

        {/* ── Visual divider ───────────────────────────────────────────── */}
        <div
          aria-hidden="true"
          style={{
            height: '1px',
            background: 'linear-gradient(90deg, transparent, var(--color-border), transparent)',
          }}
        />

        {/* ── Fog catalog ─────────────────────────────────────────────── */}
        <section>
          <h2
            style={{
              margin: '0 0 16px',
              fontSize: '13px',
              fontWeight: 600,
              color: 'var(--color-muted-foreground)',
              textTransform: 'uppercase',
              letterSpacing: '.05em',
            }}
          >
            Tipos de niebla en Argentina
          </h2>
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fill, minmax(min(300px, 100%), 1fr))',
              gap: '14px',
            }}
          >
            {FOG_TYPES.map(fog => (
              <FogCard key={fog.id} fog={fog} />
            ))}
          </div>
        </section>

        {/* ── Footer note ─────────────────────────────────────────────── */}
        <p
          style={{
            margin: 0,
            fontSize: '12px',
            color: 'var(--color-muted-foreground)',
            textAlign: 'center',
            paddingBottom: '8px',
          }}
        >
          Visibilidad · Estándares WMO
        </p>

      </div>
    </FadeContent>
  )
}
