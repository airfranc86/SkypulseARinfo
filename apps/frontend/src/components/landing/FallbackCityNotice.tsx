import { MapPin, Navigation, Search } from 'lucide-react'
import type { FallbackNotice } from '@/lib/landingNow'
import { focusCitySearch } from './focusCitySearch'

interface Props {
  notice: FallbackNotice
  onDetectLocation: () => void
  geoLoading: boolean
}

const BUTTON =
  'inline-flex min-h-11 flex-auto items-center justify-center gap-1.5 whitespace-nowrap rounded-lg px-2 text-sm font-semibold hover:opacity-85 disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[color:var(--color-primary)]'

/**
 * "Estás viendo Buenos Aires" with the two ways out, shown only while the city is the default. The app does not ask for the
 * location on its own (AUDITORIA-UX.md, U04), so this is what a first visit has to notice.
 */
export function FallbackCityNotice({ notice, onDetectLocation, geoLoading }: Props) {
  return (
    <div
      className="mb-4 rounded-xl px-4 py-3"
      style={{ background: 'rgba(200,168,75,0.08)', border: '1px solid rgba(200,168,75,0.35)' }}
    >
      <p className="flex items-center gap-2 text-sm font-medium" style={{ color: 'var(--color-foreground)' }}>
        <MapPin size={16} strokeWidth={1.75} className="shrink-0" style={{ color: 'var(--color-primary)' }} aria-hidden="true" />
        {notice.lead}
      </p>
      <div className="mt-2 flex flex-wrap gap-2">
        <button
          type="button"
          onClick={onDetectLocation}
          disabled={geoLoading}
          className={BUTTON}
          style={{ background: 'var(--color-primary)', color: 'var(--color-background)' }}
        >
          <Navigation size={16} aria-hidden="true" />
          {geoLoading ? 'Buscando…' : notice.locate}
        </button>
        <button
          type="button"
          onClick={focusCitySearch}
          className={BUTTON}
          style={{ border: '1px solid rgba(200,168,75,0.5)', color: 'var(--color-primary)' }}
        >
          <Search size={16} aria-hidden="true" />
          {notice.action}
        </button>
      </div>
    </div>
  )
}
