import { Mountain } from 'lucide-react'
import { useVolcanes } from '@/hooks/useWeather'
import type { AlertLevel, Volcan } from '@/lib/api'
import {
  VOLCAN_LEGEND_LEVELS,
  activeVolcanAlerts,
  isVolcanAlert,
  volcanDataNotice,
  volcanLevelStyle,
  type VolcanDataNotice,
} from '@/lib/volcanStatus'
import { FadeContent } from '@/components/animated/FadeContent'
import { ElectricBorder } from '@/components/animated/ElectricBorder'
import { ModelBadge } from '@/components/ui/ModelBadge'
import { ColdStartNotice, LoadError } from '@/components/ui/LoadError'
import { southWest } from '@/lib/coordenadas'
import { isWaitingForColdStart } from '@/lib/loadError'
import { PageHeader } from '@/components/ui/PageHeader'
import { MeltText } from '@/components/animated/MeltText'

// ---------------------------------------------------------------------------
// Sub-components
// ---------------------------------------------------------------------------

function AlertChip({ level }: { level: AlertLevel }) {
  const cfg = volcanLevelStyle(level)
  return (
    <span
      className="inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-1 rounded uppercase tracking-wide"
      style={{ color: cfg.hex, background: cfg.bg, border: `1px solid ${cfg.border}` }}
    >
      <span className="size-1.5 rounded-full shrink-0" style={{ background: cfg.hex }} />
      {cfg.label}
    </span>
  )
}

function VolcanCard({ volcan, featured = false }: { volcan: Volcan; featured?: boolean }) {
  const cfg = volcanLevelStyle(volcan.alert_level)
  const isAlert = isVolcanAlert(volcan)

  const inner = (
    <a
      href={volcan.segemar_url}
      target="_blank"
      rel="noopener noreferrer"
      className="block rounded-xl p-5 h-full transition-colors hover:bg-white/[.03]"
      style={{ background: 'var(--color-card)', border: `1px solid ${isAlert ? cfg.border : 'var(--color-border)'}` }}
    >
      <div className="flex items-start justify-between gap-3 mb-3">
        <div className="flex-1 min-w-0">
          <h2
            className={`font-semibold leading-tight mb-0.5 ${featured ? 'text-xl' : 'text-base'}`}
            style={{ fontFamily: 'var(--font-serif)', color: 'var(--color-foreground)' }}
          >
            {volcan.name}
          </h2>
          <p className="text-xs uppercase tracking-widest" style={{ color: 'var(--color-muted-foreground)' }}>
            {volcan.province}
            {volcan.ranking != null && (
              <span className="ml-2" style={{ color: '#c8a84b' }}>· {volcan.ranking}.º en el ranking de riesgo</span>
            )}
          </p>
        </div>
        <AlertChip level={volcan.alert_level} />
      </div>

      {featured && (
        <p className="text-xs leading-relaxed mb-3" style={{ color: 'var(--color-muted-foreground)' }}>
          Volcán de mayor riesgo en Argentina. Localidades de Caviahue y Copahue a 8 km del cráter.
        </p>
      )}

      <div className="flex items-center justify-between mt-3">
        <span className="text-xs" style={{ color: 'var(--color-muted-foreground)' }}>
          {southWest(volcan.lat, volcan.lon)}
        </span>
        <span className="text-xs" style={{ color: 'var(--color-info)' }}>Ver en SEGEMAR →</span>
      </div>
    </a>
  )

  if (isAlert) {
    return (
      <ElectricBorder color={cfg.hex} chaos={0.12} speed={0.6} displacement={24} borderRadius={12}>
        {inner}
      </ElectricBorder>
    )
  }
  return inner
}

function ActiveAlertBanner({ volcanes }: { volcanes: Volcan[] }) {
  const active = activeVolcanAlerts(volcanes)
  const hasRojo = active.some(v => v.alert_level === 'rojo')
  const color = hasRojo ? '#ff6b6b' : '#f06b5a'
  const borderColor = hasRojo ? 'rgba(255,51,51,.40)' : 'rgba(224,85,69,.35)'
  const bgColor     = hasRojo ? 'rgba(255,51,51,.07)' : 'rgba(224,85,69,.06)'

  return (
    <div
      className="rounded-xl px-5 py-4 mb-6"
      style={{ background: bgColor, border: `1px solid ${borderColor}` }}
    >
      <p className="text-xs font-semibold uppercase tracking-widest mb-1" style={{ color }}>
        🌋 Alerta volcánica activa
      </p>
      <p className="text-sm font-medium mb-1" style={{ color: 'var(--color-foreground)' }}>
        {active.map(v => v.name).join(', ')} — nivel {hasRojo ? 'rojo' : 'naranja'}
      </p>
      <p className="text-xs" style={{ color: 'var(--color-muted-foreground)' }}>
        Seguí el monitoreo oficial en{' '}
        <a
          href="https://oavv.segemar.gob.ar"
          target="_blank"
          rel="noopener noreferrer"
          style={{ color: 'var(--color-info)' }}
        >
          oavv.segemar.gob.ar
        </a>
      </p>
    </div>
  )
}

/** Aviso discreto en ámbar (mismo estilo que los avisos de Previsión): faltan datos de OAVV. */
function MissingDataNotice({ notice }: { notice: VolcanDataNotice }) {
  return (
    <div
      className="rounded-xl px-4 pt-3 pb-1 mb-6 text-sm"
      role="status"
      style={{ border: '1px solid rgba(240,160,48,0.3)', background: 'rgba(240,160,48,0.06)', color: 'var(--color-muted-foreground)' }}
    >
      <p className="font-semibold mb-1" style={{ color: 'var(--color-foreground)' }}>{notice.title}</p>
      <p>{notice.text}</p>
      <a
        href={notice.href}
        target="_blank"
        rel="noopener noreferrer"
        className="inline-flex items-center min-h-11 font-medium"
        style={{ color: '#f0a030' }}
      >
        Probar el sitio de SEGEMAR →
      </a>
    </div>
  )
}

function PageSkeleton() {
  return (
    <div className="space-y-5 animate-pulse">
      <div className="h-20 rounded-xl" style={{ background: 'var(--color-muted)' }} />
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {Array.from({ length: 10 }).map((_, i) => (
          <div
            key={i}
            className={`h-32 rounded-xl ${i === 0 ? 'sm:col-span-2 lg:col-span-2' : ''}`}
            style={{ background: 'var(--color-muted)' }}
          />
        ))}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------

export function Volcanes() {
  const { data, isFetching, error, refetch, failureCount, failureReason } = useVolcanes()
  // While the cold-start retries run there is a waiting notice instead of an error; during
  // any other load (first one or a manual "Reintentar") the skeleton, and the error only
  // once the query stopped fetching (FRA-340).
  const waitingColdStart = isWaitingForColdStart({ hasData: Boolean(data), isFetching, failureCount, failureReason })
  const showSkeleton = !data && isFetching && !waitingColdStart
  const showError = Boolean(error) && !isFetching

  const featured = data?.volcanes.find(v => v.ranking === 1) ?? null
  const rest      = data?.volcanes.filter(v => v.ranking !== 1) ?? []
  const notice    = volcanDataNotice(data)

  return (
    <div>
      {/* Header */}
      <PageHeader
        titleNode={<MeltText text="Volcanes" fontSize="1.5rem" />}
        icon={<Mountain size={32} style={{ color: '#f06b5a' }} />}
        title="Volcanes"
        subtitle="10 volcanes de Argentina y la frontera · OAVV-SEGEMAR"
        accentColor="#e05545"
        modelBadge={<ModelBadge model="segemar" variant="header" />}
      />

      {/* Scale legend */}
      <div className="flex gap-3 flex-wrap mb-6">
        {VOLCAN_LEGEND_LEVELS.map(level => {
          const cfg = volcanLevelStyle(level)
          return (
            <span
              key={level}
              className="inline-flex items-center gap-1.5 text-xs px-2.5 py-1 rounded"
              style={{ color: cfg.hex, background: cfg.bg, border: `1px solid ${cfg.border}` }}
            >
              <span className="size-1.5 rounded-full" style={{ background: cfg.hex }} />
              {cfg.label}
            </span>
          )
        })}
      </div>

      {showSkeleton && <PageSkeleton />}
      {waitingColdStart && <ColdStartNotice />}
      {showError && <LoadError error={error} onRetry={() => { void refetch() }} />}

      {data && (
        <FadeContent>
          {/* Aviso de datos faltantes: OAVV no respondió para algún volcán */}
          {notice && <MissingDataNotice notice={notice} />}

          {/* Banner de alerta activa: solo volcanes con dato */}
          {activeVolcanAlerts(data.volcanes).length > 0 && <ActiveAlertBanner volcanes={data.volcanes} />}

          {/* Grid: Copahue destacado + resto */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {featured && (
              <div className="sm:col-span-2 lg:col-span-2">
                <VolcanCard volcan={featured} featured />
              </div>
            )}
            {rest.map(v => (
              <VolcanCard key={v.id} volcan={v} />
            ))}
          </div>

          {/* Footer */}
          <p className="mt-6 text-xs text-center" style={{ color: 'var(--color-muted-foreground)' }}>
            OAVV · SEGEMAR · Fuente oficial · Se actualiza cada 2 horas ·{' '}
            <a
              href="https://oavv.segemar.gob.ar/monitoreo-volcanico/"
              target="_blank"
              rel="noopener noreferrer"
              style={{ color: 'var(--color-info)' }}
            >
              Ver mapa completo
            </a>
          </p>
        </FadeContent>
      )}
    </div>
  )
}
