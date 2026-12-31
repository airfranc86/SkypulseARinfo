/**
 * Qué sismo destaca la página de Terremotos (AUDITORIA-UX.md, U01; reemplaza la regla de FRA-103): el más fuerte de las
 * últimas 24 h si llega a M 4,5 y, si no, el más reciente. Módulo puro para poder probarlo con `node --test`.
 */

/** Lo que hace falta de un sismo para elegir (compatible con `EarthquakeEvent`). */
export interface QuakeLike {
  id: string
  magnitude: number
  occurred_at: string
}

const STRONG_MAGNITUDE = 4.5
const HOUR_MS = 3_600_000
const DAY_MS = 24 * HOUR_MS
const URGENT_MS = 2 * HOUR_MS
/** Máximo de sismos que pide el backend (emsc.py y usgs.py): con la lista llena puede faltar parte del día. */
const LIST_LIMIT = 100

export interface FeaturedQuake<T extends QuakeLike> {
  event: T
  kind: 'strongest' | 'latest'
  /** Fuerte y de menos de 2 h: el único que lleva el tratamiento que pulsa. */
  urgent: boolean
  /** El más reciente, si es otro que el destacado. */
  latest: T | null
  /** Se puede afirmar que no hubo ninguno de M 4,5 o más en las últimas 24 h. */
  noStrongToday: boolean
}

export function featuredQuake<T extends QuakeLike>(events: readonly T[], now: number): FeaturedQuake<T> | null {
  const ageMs = (e: T) => now - Date.parse(e.occurred_at)
  const byRecency = [...events].sort((a, b) => ageMs(a) - ageMs(b))
  const latest = byRecency[0]
  if (!latest) return null

  // `reduce` sobre la lista por recencia: a igual magnitud se queda el más reciente.
  const strongest = byRecency
    .filter(e => ageMs(e) <= DAY_MS && e.magnitude >= STRONG_MAGNITUDE)
    .reduce<T | null>((best, e) => (best === null || e.magnitude > best.magnitude ? e : best), null)

  if (strongest) {
    return {
      event: strongest,
      kind: 'strongest',
      urgent: ageMs(strongest) < URGENT_MS,
      latest: strongest === latest ? null : latest,
      noStrongToday: false,
    }
  }
  const coversDay = events.length < LIST_LIMIT || ageMs(byRecency[byRecency.length - 1]) >= DAY_MS
  return { event: latest, kind: 'latest', urgent: false, latest: null, noStrongToday: coversDay }
}

const KM = new Intl.NumberFormat('es-AR', { maximumFractionDigits: 0, useGrouping: true })

/** "a 1.434 km de Córdoba": la distancia va siempre con el lugar desde donde se mide. */
export function distanceText(km: number, label: string): string {
  return `a ${KM.format(km)} km de ${label === 'Mi ubicación' ? 'tu ubicación' : label}`
}
