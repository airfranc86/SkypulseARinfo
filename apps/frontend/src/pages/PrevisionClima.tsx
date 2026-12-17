import { useState } from 'react'
import { CloudSun, ChevronDown } from 'lucide-react'
import { useWeatherDashboard, useSmnAlertas, isColdStart, isProviderSaturated, isClientError } from '@/hooks/useWeather'
import type { LocationState } from '@/hooks/useLocation'
import { forecastNotes, formatClock } from '@/lib/weatherLabels'
import { forecastUpdatedIso } from '@/lib/forecastAge'
import { forecastSourceLine } from '@/lib/currentObservation'
import { buildVerdict, entriesFromNow, gustsByDate, rainWindowsByDate, type VerdictLine } from '@/lib/weatherVerdict'
import { criticalLevel, dedupeAlertas, isSmnUnavailable, showSmnSourceLink, type CriticalLevel } from '@/lib/smnAlertas'
import { FadeContent } from '@/components/animated/FadeContent'
import { ForecastAgeNotice } from '@/components/clima/ForecastAgeNotice'
import { WeatherHero } from '@/components/clima/WeatherHero'
import { SmnAlertasBlock } from '@/components/clima/SmnAlertasBlock'
import { SmnFallbackLink } from '@/components/clima/SmnFallbackLink'
import { DayArc } from '@/components/clima/DayArc'
import { Forecast7d, ForecastModelPanel } from '@/components/clima/Forecast7d'
import type { ForecastModel } from '@/components/clima/Forecast7d'
import { ErrorMessage } from '@/components/ui/ErrorMessage'
import type { DailyEntry, HourlyEntry, SmnAlerta, WeatherDashboardResponse } from '@/lib/api'

interface Props { location: LocationState | null }

/** Mensaje para el usuario según el fallo: cold start, proveedor saturado, error de validación
 *  del backend, o cualquier otro. */
function dashboardErrorMessage(error: Error): string {
  if (isColdStart(error)) return 'El servicio tardó en responder al despertar.'
  if (isProviderSaturated(error)) return 'El proveedor de datos del clima no está respondiendo. Probá de nuevo más tarde.'
  if (isClientError(error)) return error.message
  return 'No pudimos cargar la previsión. Probá de nuevo en unos segundos.'
}

export function PrevisionClima({ location }: Props) {
  const [forecastModel, setForecastModel] = useState<ForecastModel>('consensus')
  const { data, isLoading, isFetching, isPlaceholderData, error, refetch, failureCount, failureReason } = useWeatherDashboard(location?.lat ?? null, location?.lon ?? null, forecastModel)
  const avisos = useAvisosView(location)

  // El día abierto en "Día a día" (sus horas a la vista). Uno a la vez: abrir otro cierra el anterior.
  const [openDate, setOpenDate] = useState<string | null>(null)
  const toggleDay = (date: string) => setOpenDate((current) => (current === date ? null : date))

  const view = data ? buildDashboardView(data, avisos.alertas) : null
  const retry = retryNoticeKind(!data, isFetching, failureCount, failureReason)

  return (
    // Una sola columna con ancho máximo: en escritorio la lista no se estira hasta el borde y el ojo
    // no cruza la pantalla entera para ir del día al viento. En el celular no cambia nada.
    <div className="max-w-3xl mx-auto">
      <PageHeader location={location} updatedAt={data ? formatClock(forecastUpdatedIso(data)) : null} />

      <p role="status" className="sr-only">{liveMessage(location, isLoading, Boolean(data))}</p>

      {/* Avisos oficiales del SMN — fuera de la rama de datos: son lo más urgente y no pueden depender
          de que el pronóstico cargue. Si el SMN no respondió no se pinta nada acá (queda un enlace
          discreto al pie); mientras llegan hay una línea reservada. */}
      <SmnAlertasBlock
        alertas={avisos.alertas}
        unavailable={avisos.unavailable}
        nowMs={avisos.nowMs}
        pending={avisos.loading}
      />

      {retry === 'waking' && <RetryNotice text="Despertando el servidor — puede tardar unos segundos, es solo la primera vez del día." />}
      {retry === 'provider' && <RetryNotice text="El proveedor de datos del clima no responde — reintentando…" />}
      {(location === null || isLoading) && retry === null && <PageSkeleton />}
      {error && retry === null && (
        <ErrorMessage message={dashboardErrorMessage(error as Error)} onRetry={() => { void refetch() }} />
      )}

      {data && view && location && (
        <ForecastBody
          data={data}
          view={view}
          severity={avisos.severity}
          refreshing={isPlaceholderData}
          openDate={openDate}
          onToggleDay={toggleDay}
          forecastModel={forecastModel}
          onModelChange={setForecastModel}
        />
      )}

      {/* Pie de la página: un enlace discreto a la fuente oficial, con o sin avisos. */}
      {showSmnSourceLink(Boolean(data), Boolean(error)) && <SmnFallbackLink />}
    </div>
  )
}

/** Los avisos del SMN de la ubicación, listos para pintar. */
function useAvisosView(location: LocationState | null) {
  // `isLoading` y no `isPending`: sin ubicación la consulta está apagada y `isPending` seguiría en true
  // para siempre, con la línea "Consultando avisos del SMN…" colgada.
  const { data, isError, isLoading } = useSmnAlertas(location?.lat ?? null, location?.lon ?? null)
  // Sin dato del SMN, "sin avisos" sería una afirmación que no podemos hacer.
  const unavailable = isSmnUnavailable(isError, data)
  // El backend ya trae cada aviso una vez (#200); esto es la red por si una copia se cuela igual.
  const alertas = unavailable ? [] : dedupeAlertas(data?.alertas ?? [])
  return {
    alertas,
    unavailable,
    loading: isLoading,
    // Solo naranja y rojo cambian el peso del héroe (borde y brillo del color del aviso) y encabezan el veredicto.
    severity: criticalLevel(alertas),
    nowMs: data ? Date.parse(data.fetched_at) : Number.NaN,
  }
}

/**
 * Dos causas muestran un aviso de "reintentando" en vez del skeleton genérico o un error crudo: el backend
 * (Render free-tier) hibernando (primer request del día, 20-30s) o el proveedor de datos upstream sin
 * responder (ver isProviderSaturated). isFetching es clave acá: failureCount/failureReason NO se resetean
 * cuando los reintentos se agotan (solo al tener éxito), así que sin este chequeo el aviso queda pegado para
 * siempre tras el último fallo, ocultando el ErrorMessage. Con cualquier otro error, mientras se reintenta
 * sigue el skeleton: el aviso solo reemplaza al skeleton cuando hay aviso que mostrar.
 */
function retryNoticeKind(noData: boolean, isFetching: boolean, failureCount: number, failureReason: unknown): 'waking' | 'provider' | null {
  if (!(noData && isFetching && failureCount > 0)) return null
  if (isColdStart(failureReason)) return 'waking'
  return isProviderSaturated(failureReason) ? 'provider' : null
}

/** Región viva: al cambiar de ciudad la pantalla se reemplaza y un lector de pantalla
 *  no se entera de que cargó otra cosa. */
function liveMessage(location: LocationState | null, isLoading: boolean, hasData: boolean): string {
  if (!location) return ''
  if (isLoading) return `Cargando la previsión de ${location.label}…`
  return hasData ? `Previsión de ${location.label} actualizada.` : ''
}

/** Encabezado de una línea: la ciudad y la frescura del dato. El título de la página sigue
 *  siendo el h1 (para lectores de pantalla); a la vista ya lo dice el chip activo del menú.
 *  Sin badge de modelos: el usuario final no ve nombres de modelos (FRA-341); el crédito
 *  visible es "Datos: SkyPulse" en el pie de la app. */
function PageHeader({ location, updatedAt }: { location: LocationState | null; updatedAt: string | null }) {
  return (
    <header className="mb-4 flex items-center gap-2 min-h-7">
      <CloudSun size={20} className="shrink-0" style={{ color: '#c8a84b' }} aria-hidden="true" />
      <h1 className="sr-only">Previsión del clima</h1>
      {location && (
        <p className="text-base min-w-0">
          <span className="font-medium" style={{ color: 'var(--color-foreground)' }}>{location.label}</span>
          {updatedAt && (
            <span style={{ color: 'var(--color-muted-foreground)' }}> · Actualizado {updatedAt}</span>
          )}
        </p>
      )}
    </header>
  )
}

/** Lo derivado de la respuesta del dashboard que pintan el héroe y "Día a día". */
interface DashboardView {
  nowMs: number
  verdict: VerdictLine[]
  rainWindows: Record<string, string>
  gusts: Record<string, number>
  today: DailyEntry | undefined
  hoursByDate: Record<string, HourlyEntry[]>
  notes: string[]
}

function buildDashboardView(data: WeatherDashboardResponse, alertas: SmnAlerta[]): DashboardView {
  // Hora de referencia: cuándo el servidor armó este pronóstico. Con NaN nada se recorta.
  const nowMs = Date.parse(data.fetched_at)
  const upcoming = entriesFromNow(data.hourly.entries, nowMs)
  return {
    nowMs,
    verdict: buildVerdict(
      data.hourly.entries,
      nowMs,
      data.rain_today.status_text.toLowerCase().includes('llovizna'),
      alertas,
      windDirByDate(data.forecast_7d),
    ),
    rainWindows: rainWindowsByDate(upcoming),
    gusts: gustsByDate(upcoming),
    today: data.forecast_7d.find((day) => day.day_label === 'Hoy'),
    hoursByDate: groupByDate(upcoming),
    notes: forecastNotes(data),
  }
}

interface ForecastBodyProps {
  data: WeatherDashboardResponse
  view: DashboardView
  severity: CriticalLevel | null
  refreshing: boolean
  openDate: string | null
  onToggleDay: (date: string) => void
  forecastModel: ForecastModel
  onModelChange: (model: ForecastModel) => void
}

/** Orden: "ahora" (el héroe) y después "Día a día", una sola lista de 7 días con las horas de
 *  cada día adentro. Sol, luna y el selector de modelo van plegados al final: pocos los buscan. */
function ForecastBody({ data, view, severity, refreshing, openDate, onToggleDay, forecastModel, onModelChange }: ForecastBodyProps) {
  return (
    <FadeContent>
      <div className="space-y-4">
        <ForecastAgeNotice forecastFetchedAt={data.forecast_fetched_at} />
        {view.notes.length > 0 && <SourceNotes notes={view.notes} />}

        {/* Hero (SMN) — el primer viewport es esto y nada más.
            El wrapper recorta el brillo del BorderGlow (se extiende 40 px fuera de la
            tarjeta): sin él la página desborda en horizontal en mobile. Los -mx-3/px-3
            dejan 12 px de brillo a cada lado dentro de la gutter de 16 px. */}
        <div className="-mx-3 px-3 overflow-x-clip">
          <WeatherHero
            current={data.current}
            today={view.today}
            verdict={view.verdict}
            severity={severity}
          />
        </div>

        {/* Día a día: los 7 días en una lista; tocar un día abre sus horas debajo */}
        <Forecast7d
          days={data.forecast_7d}
          refreshing={refreshing}
          rainWindows={view.rainWindows}
          gusts={view.gusts}
          forecastModels={data.forecast_models}
          hoursByDate={view.hoursByDate}
          nowMs={view.nowMs}
          openDate={openDate}
          onToggleDay={onToggleDay}
          sourceLine={forecastSourceLine(formatClock(forecastUpdatedIso(data)))}
        />

        <MoreDetail data={data} forecastModel={forecastModel} onModelChange={onModelChange} />
      </div>
    </FadeContent>
  )
}

/** Lo que pocos necesitan, plegado: sol y luna, y el selector de modelo. */
function MoreDetail({ data, forecastModel, onModelChange }: {
  data: WeatherDashboardResponse
  forecastModel: ForecastModel
  onModelChange: (model: ForecastModel) => void
}) {
  return (
    <details
      className="group rounded-2xl overflow-hidden"
      style={{ background: 'var(--color-card)', border: '1px solid var(--color-border)' }}
    >
      <summary
        className="px-5 min-h-[44px] flex items-center justify-between gap-3 cursor-pointer select-none text-sm font-medium list-none [&::-webkit-details-marker]:hidden"
        style={{ color: 'var(--color-foreground)' }}
      >
        Más detalle: sol, luna y modelos
        <ChevronDown
          size={16}
          aria-hidden="true"
          className="shrink-0 transition-transform motion-reduce:transition-none group-open:rotate-180"
          style={{ color: 'var(--color-muted-foreground)' }}
        />
      </summary>
      <div className="px-5 pb-5 pt-1 space-y-5">
        <DayArc
          dayArc={data.day_arc}
          moonPhase={data.moon_phase}
          snowLevelM={data.snow_level_m}
        />
        <ForecastModelPanel selectedModel={forecastModel} onModelChange={onModelChange} />
      </div>
    </details>
  )
}

interface RetryNoticeProps {
  /** Texto del aviso — varía según la causa del reintento (cold start vs. proveedor saturado). */
  text: string
}

/** Aviso mientras react-query reintenta: backend (Render free-tier) despertando o
 *  proveedor de datos upstream sin responder. */
function RetryNotice({ text }: RetryNoticeProps) {
  return (
    <div
      className="rounded-xl px-4 py-3 mb-4 flex items-center gap-3 text-sm"
      role="status"
      style={{ border: '1px solid rgba(240,160,48,0.3)', background: 'rgba(240,160,48,0.06)', color: 'var(--color-muted-foreground)' }}
    >
      <svg
        viewBox="0 0 24 24"
        fill="none"
        stroke="#f0a030"
        strokeWidth="1.75"
        strokeLinecap="round"
        strokeLinejoin="round"
        className="flex-shrink-0"
        style={{ width: '1.25rem', height: '1.25rem' }}
        aria-hidden="true"
      >
        <path d="M12 3.2a8.8 8.8 0 0 1 8.8 8.8" strokeWidth="2">
          <animateTransform attributeName="transform" type="rotate" values="0 12 12;360 12 12" dur="1.4s" repeatCount="indefinite" />
        </path>
        <path d="M12 19a7 7 0 0 1-7-7" strokeWidth="2" strokeOpacity=".55">
          <animateTransform attributeName="transform" type="rotate" values="360 12 12;0 12 12" dur="1.05s" repeatCount="indefinite" />
        </path>
      </svg>
      {text}
    </div>
  )
}

/** Qué fuentes no respondieron y qué cambia por eso, en hechos y sin alarma. */
function SourceNotes({ notes }: { notes: string[] }) {
  return (
    <div
      className="rounded-xl px-4 py-3 space-y-1 text-xs leading-relaxed"
      style={{ border: '1px solid rgba(240,160,48,0.3)', background: 'rgba(240,160,48,0.06)', color: 'var(--color-muted-foreground)' }}
    >
      {notes.map(note => <p key={note}>{note}</p>)}
    </div>
  )
}

/** Refleja la proporción real: hero grande, la lista de días y la franja plegada de abajo. */
function PageSkeleton() {
  return (
    <div className="space-y-4 animate-pulse motion-reduce:animate-none" aria-busy="true">
      <div className="h-72 sm:h-80 rounded-2xl" style={{ background: 'var(--color-muted)' }} />
      <div className="h-96 rounded-2xl" style={{ background: 'var(--color-muted)' }} />
      <div className="h-12 rounded-2xl" style={{ background: 'var(--color-muted)' }} />
    </div>
  )
}

/** Las horas agrupadas por fecha, en el orden en que llegan. */
function groupByDate(entries: HourlyEntry[]): Record<string, HourlyEntry[]> {
  const byDate: Record<string, HourlyEntry[]> = {}
  for (const entry of entries) (byDate[entry.date] ??= []).push(entry)
  return byDate
}

/** La dirección dominante del viento de cada día: el veredicto la usa para decir de dónde vienen las ráfagas. */
function windDirByDate(days: DailyEntry[]): Record<string, number | null> {
  return Object.fromEntries(days.map((day) => [day.date, day.wind_dir_dominant_deg ?? null]))
}
