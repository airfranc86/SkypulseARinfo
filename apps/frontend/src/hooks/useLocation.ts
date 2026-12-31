import { useState, useCallback, useEffect, useRef } from 'react'
import type { City } from '@/lib/cities-ar'
import { AR_CITIES } from '@/lib/cities-ar'
import { parseLocationSource, type LocationSource } from '@/lib/locationSource'
import { FALLBACK_LOCATION, isFallbackLocation } from '@/lib/landingNow'
import { mayRefreshGps } from '@/lib/ubicacion'

/** Returns the name of the nearest city within ~80 km, or 'Mi ubicación'. */
function nearestCityLabel(lat: number, lon: number): string {
  let best = ''
  let minDist = Infinity
  for (const city of AR_CITIES) {
    // Euclidean approximation — good enough for label resolution
    const d = Math.sqrt((city.lat - lat) ** 2 + (city.lon - lon) ** 2)
    if (d < minDist) { minDist = d; best = city.name }
  }
  return minDist < 0.72 ? best : 'Mi ubicación'  // 0.72° ≈ 80 km
}

export interface LocationState {
  lat: number
  lon: number
  label: string
  /** Cómo se obtuvo; ausente en entradas guardadas antes de este campo (origen desconocido). */
  source?: LocationSource
}

const STORAGE_KEY = 'skypulse:location'

function loadStoredLocation(): LocationState | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as unknown
    if (
      typeof parsed === 'object' &&
      parsed !== null &&
      'lat' in parsed &&
      'lon' in parsed &&
      'label' in parsed &&
      typeof (parsed as LocationState).lat === 'number' &&
      typeof (parsed as LocationState).lon === 'number' &&
      typeof (parsed as LocationState).label === 'string'
    ) {
      const stored = parsed as LocationState
      // `source` es opcional: las entradas viejas sin él siguen cargando (origen desconocido).
      return { lat: stored.lat, lon: stored.lon, label: stored.label, source: parseLocationSource((parsed as { source?: unknown }).source) }
    }
    return null
  } catch {
    return null
  }
}

function saveLocation(loc: LocationState): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(loc))
  } catch {
    // localStorage may be unavailable (private mode, quota exceeded) — silently ignore
  }
}

/** The geolocation permission without asking for it; null when the browser does not say. */
async function geoPermission(): Promise<PermissionState | null> {
  try {
    return (await navigator.permissions.query({ name: 'geolocation' })).state
  } catch {
    return null
  }
}

export function useLocation() {
  const [location, setLocation] = useState<LocationState>(() => loadStoredLocation() ?? FALLBACK_LOCATION)
  const [geoLoading, setGeoLoading] = useState(false)
  const [geoError, setGeoError] = useState<string | null>(null)
  // Number of the latest choice: a GPS answer that arrives after the person picked a city is dropped.
  const requestId = useRef(0)

  const selectCity = useCallback((city: City) => {
    requestId.current += 1
    const loc: LocationState = { lat: city.lat, lon: city.lon, label: city.name, source: 'city' }
    setGeoError(null)
    setGeoLoading(false)
    setLocation(loc)
    saveLocation(loc)
  }, [])

  const locate = useCallback((silent: boolean) => {
    const id = ++requestId.current
    if (!navigator.geolocation) {
      if (!silent) setGeoError('Tu navegador no soporta geolocalización.')
      return
    }
    if (!silent) setGeoLoading(true)
    setGeoError(null)
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        if (requestId.current !== id) return
        // Round to 4 decimal places (~11m precision) to suppress GPS jitter
        const newLat = Math.round(pos.coords.latitude  * 10000) / 10000
        const newLon = Math.round(pos.coords.longitude * 10000) / 10000

        setLocation(prev => {
          // If already have a location within ~100m, keep the same object reference
          // so React bails out (no re-render) and TanStack Query sees no key change
          if (
            prev.source === 'gps' &&
            Math.abs(prev.lat - newLat) < 0.001 &&
            Math.abs(prev.lon - newLon) < 0.001
          ) {
            return prev
          }
          const loc: LocationState = {
            lat: newLat,
            lon: newLon,
            label: nearestCityLabel(newLat, newLon),
            source: 'gps',
          }
          saveLocation(loc)
          return loc
        })
        setGeoLoading(false)
      },
      (err) => {
        if (requestId.current !== id) return
        setGeoLoading(false)
        // The location on screen stays; a background refresh that fails is not the person's problem.
        if (silent) return
        setGeoError(
          err.code === GeolocationPositionError.PERMISSION_DENIED
            ? 'Permiso de ubicación denegado. Buscá tu ciudad manualmente.'
            : 'No se pudo detectar la ubicación. Buscá tu ciudad.',
        )
      },
      { timeout: 8000 },
    )
  }, [])

  /** Only from a tap: the browser may ask for the permission. */
  const detectLocation = useCallback(() => locate(false), [locate])

  // On opening, refresh only the location of whoever chose the GPS and already allowed it; never ask.
  const initialSource = useRef(location.source)
  useEffect(() => {
    if (initialSource.current !== 'gps') return
    const id = requestId.current
    let mounted = true
    void geoPermission().then((permission) => {
      if (mounted && requestId.current === id && mayRefreshGps(initialSource.current, permission)) locate(true)
    })
    return () => { mounted = false }
  }, [locate])

  // True while the Buenos Aires default is on screen: nobody chose a city nor shared the location yet.
  const isFallback = isFallbackLocation(location)

  return { location, isFallback, geoLoading, geoError, selectCity, detectLocation }
}
