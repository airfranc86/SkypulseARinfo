import { useHacerDeporte, useWeatherDashboard } from '@/hooks/useWeather'
import type { LocationState } from '@/hooks/useLocation'
import { SportBlock } from '@/components/clima/SportBlock'
import { PageHeader } from '@/components/ui/PageHeader'
import { MadrugadaNote } from '@/components/ui/MadrugadaNote'
import { ColdStartNotice, LoadError } from '@/components/ui/LoadError'
import { isWaitingForColdStart } from '@/lib/loadError'
import { WeatherIcon } from '@/components/ui/WeatherIcon'
import { TOOL_HEADER_ICON_CODES, TOOL_HEADER_ICON_SIZE } from '@/lib/toolIcons'

interface Props { location: LocationState | null }

export function HacerDeporte({ location }: Props) {
  const lat = location?.lat ?? null
  const lon = location?.lon ?? null
  const { data, isFetching, error, refetch, failureCount, failureReason } = useHacerDeporte(lat, lon)
  const { data: dash } = useWeatherDashboard(lat, lon)

  // While the cold-start retries run there is a waiting notice instead of an error; during
  // any other load (first one or a manual "Reintentar") the skeleton, and the error only
  // once the query stopped fetching (FRA-340).
  const waitingColdStart = isWaitingForColdStart({ hasData: Boolean(data), isFetching, failureCount, failureReason })
  const showSkeleton = !data && isFetching && !waitingColdStart
  const showError = Boolean(error) && !isFetching

  if (location === null) return <PageSkeleton />

  return (
    <div>
      <PageHeader
        icon={<WeatherIcon code={TOOL_HEADER_ICON_CODES.hacerDeporte} size={TOOL_HEADER_ICON_SIZE} />}
        title="Hacer deporte"
        subtitle={location.label}
        accentColor="#3fb8c4"
      />

      {showSkeleton && <PageSkeleton />}
      {waitingColdStart && <ColdStartNotice />}
      {showError && <LoadError error={error} onRetry={() => { void refetch() }} />}
      {data && (
        <div className="space-y-3">
          <SportBlock
            lat={lat}
            lon={lon}
            current={dash?.current ?? null}
            hourlyEntries={dash?.hourly.entries.slice(0, 12)}
          />
          <MadrugadaNote />
        </div>
      )}
    </div>
  )
}

function PageSkeleton() {
  return (
    <div className="space-y-4 animate-pulse">
      <div className="h-36 rounded-2xl" style={{ background: 'var(--color-muted)' }} />
    </div>
  )
}
