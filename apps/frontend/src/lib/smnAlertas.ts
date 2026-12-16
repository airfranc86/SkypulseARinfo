import type { SmnAlerta, SmnAlertasResponse } from '@/lib/api'

export type AlertLevel = 'rojo' | 'naranja' | 'amarillo' | 'verde' | 'otro'
export type CriticalLevel = 'rojo' | 'naranja'
/** Niveles que pueden encabezar el titular del héroe: los críticos y el amarillo (que pesa menos). */
export type HeadlineLevel = CriticalLevel | 'amarillo'

/** Fuente oficial de los avisos: destino de todos los enlaces a smn.gob.ar. */
export const SMN_URL = 'https://www.smn.gob.ar/'

export interface SmnAlertasLocation {
  lat: number
  lon: number
}

/**
 * Decimales de las coordenadas que se mandan al backend: 2 son ~1 km, tan fino como los polígonos del
 * SMN (sus vértices están en una grilla de 0,02°). Redondear evita una consulta nueva por cada
 * variación del GPS y deja la misma clave de caché para el mismo lugar.
 */
const COORD_DECIMALS = 2

/**
 * Punto (redondeado) por el que se piden los avisos, o null mientras no hay ubicación: la consulta
 * queda apagada en vez de pedir los avisos de todo el país.
 */
export function smnAlertasLocation(lat: number | null | undefined, lon: number | null | undefined): SmnAlertasLocation | null {
  if (lat == null || lon == null || !Number.isFinite(lat) || !Number.isFinite(lon)) return null
  const factor = 10 ** COORD_DECIMALS
  return { lat: Math.round(lat * factor) / factor, lon: Math.round(lon * factor) / factor }
}

/** Clave de caché de los avisos: una entrada por zona, así que cambiar de ciudad nunca muestra los de otra. */
export function smnAlertasQueryKey(location: SmnAlertasLocation | null) {
  return ['smn-alertas', location?.lat ?? null, location?.lon ?? null] as const
}

/** Orden de gravedad: menor número = más grave. "otro" (nivel que no reconocemos) va al final. */
const RANK: Record<AlertLevel, number> = { rojo: 0, naranja: 1, amarillo: 2, verde: 3, otro: 4 }

/**
 * Colores de cada nivel, elegidos para texto de 12–14 px sobre la tarjeta (#0d1e38) y sobre el
 * mismo color al 12 %: todos superan 4,8:1. Naranja y rojo se separan también por tono, no solo
 * por brillo (antes #e05545 y #ff3333 casi no se distinguían).
 */
export const LEVEL_COLOR: Record<AlertLevel, string> = {
  rojo: '#ff5a5a',
  naranja: '#ff9142',
  amarillo: '#f5c542',
  verde: '#3ecf7a',
  otro: '#90aabb',
}

/** Nivel reconocido de un aviso del SMN; cualquier otra cosa es "otro". */
export function alertLevel(nivel: string): AlertLevel {
  const normalized = nivel.trim().toLowerCase()
  return Object.hasOwn(RANK, normalized) && normalized !== 'otro' ? (normalized as AlertLevel) : 'otro'
}

/**
 * Avisos de más a menos graves y, a igual nivel, el que empieza antes (el vigente antes que el que
 * todavía no empezó). Un aviso sin hora de inicio cuenta como vigente. Estable y sin mutar la entrada.
 */
export function sortAlertas(alertas: SmnAlerta[]): SmnAlerta[] {
  const startOf = (alerta: SmnAlerta) => parseZoned(alerta.fecha_desde) ?? Number.NEGATIVE_INFINITY
  return alertas
    .map((alerta, index) => ({ alerta, index }))
    .sort(
      (a, b) =>
        RANK[alertLevel(a.alerta.nivel)] - RANK[alertLevel(b.alerta.nivel)] ||
        startOf(a.alerta) - startOf(b.alerta) ||
        a.index - b.index,
    )
    .map(({ alerta }) => alerta)
}

const MINUTE_MS = 60_000

/** Minuto de una fecha (redondeado), o el texto tal cual si no se puede leer con zona horaria. */
function minuteKey(value: string | null): string {
  const ms = parseZoned(value)
  return ms === null ? (value ?? '').trim() : String(Math.round(ms / MINUTE_MS))
}

/**
 * Un aviso por cada aviso real. El backend ya deduplica (#200), pero si otra fuente vuelve a traer el
 * mismo aviso dos veces (una copia por zona publicada, a veces con un segundo de diferencia), acá se ve
 * una vez: mismo nivel, fenómeno, inicio y fin al minuto y mismo texto. Se queda la primera copia.
 */
export function dedupeAlertas(alertas: SmnAlerta[]): SmnAlerta[] {
  const seen = new Set<string>()
  return alertas.filter((alerta) => {
    const key = [
      alertLevel(alerta.nivel),
      (alerta.tipo ?? '').trim().toLowerCase(),
      minuteKey(alerta.fecha_desde),
      minuteKey(alerta.fecha_hasta),
      (alerta.descripcion ?? '').trim().replace(/\s+/g, ' '),
    ].join('|')
    if (seen.has(key)) return false
    seen.add(key)
    return true
  })
}

/** Los avisos críticos (naranja y rojo), del más grave al menos grave. */
export function criticalAlertas(alertas: SmnAlerta[]): SmnAlerta[] {
  return sortAlertas(alertas).filter((alerta) => {
    const level = alertLevel(alerta.nivel)
    return level === 'rojo' || level === 'naranja'
  })
}

/**
 * Avisos que entran al veredicto del héroe (rojo y naranja lo encabezan; el amarillo va al final): rojo, naranja y amarillo que no vencieron (`fecha_hasta`
 * posterior a `nowMs`) y empiezan antes de `horizonMs` (vigentes ahora o por empezar dentro del
 * horizonte). Del más grave al menos grave y, a igual nivel, el que empieza antes. Una fecha ausente o
 * sin zona horaria no descarta el aviso: no se inventa una hora para sacarlo. Sin hora de referencia
 * válida no se puede juzgar la vigencia, así que no se filtra.
 */
export function headlineAlertas(alertas: SmnAlerta[], nowMs: number, horizonMs: number): SmnAlerta[] {
  const startOf = (alerta: SmnAlerta) => parseZoned(alerta.fecha_desde) ?? Number.NEGATIVE_INFINITY
  return alertas
    .filter((alerta) => {
      const level = alertLevel(alerta.nivel)
      if (level !== 'rojo' && level !== 'naranja' && level !== 'amarillo') return false
      if (!Number.isFinite(nowMs)) return true
      const hasta = parseZoned(alerta.fecha_hasta)
      if (hasta !== null && hasta <= nowMs) return false
      return startOf(alerta) < horizonMs
    })
    .map((alerta, index) => ({ alerta, index }))
    .sort(
      (a, b) =>
        RANK[alertLevel(a.alerta.nivel)] - RANK[alertLevel(b.alerta.nivel)] ||
        startOf(a.alerta) - startOf(b.alerta) ||
        a.index - b.index,
    )
    .map(({ alerta }) => alerta)
}

/** El nivel crítico más alto entre los avisos (solo naranja y rojo cambian el peso del héroe). */
export function criticalLevel(alertas: SmnAlerta[]): CriticalLevel | null {
  const levels = alertas.map((alerta) => alertLevel(alerta.nivel))
  if (levels.includes('rojo')) return 'rojo'
  if (levels.includes('naranja')) return 'naranja'
  return null
}

/**
 * El SMN no respondió: la consulta falló o el backend contestó que la fuente no está disponible.
 * Sin dato todavía (cargando) no es una falla. Con falla "sin avisos" sería afirmar algo que no
 * sabemos, así que no se muestran avisos y la página deja, al pie, un enlace a la fuente oficial.
 */
export function isSmnUnavailable(isError: boolean, data: Pick<SmnAlertasResponse, 'available'> | undefined): boolean {
  return isError || data?.available === false
}

/**
 * El enlace a la fuente oficial (smn.gob.ar) cierra la página de Previsión **siempre**, haya o no avisos
 * y haya respondido o no el SMN. Espera a que haya pronóstico o error final: con el esqueleto o el aviso de
 * reintento todavía en pantalla se correría hacia abajo cuando llegue el contenido.
 */
export function showSmnSourceLink(hasForecast: boolean, hasFinalError: boolean): boolean {
  return hasForecast || hasFinalError
}

const AR_ZONE = 'America/Argentina/Buenos_Aires'

const parts = new Intl.DateTimeFormat('es-AR', {
  timeZone: AR_ZONE,
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  weekday: 'short',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})

interface ArClock {
  day: string
  weekday: string
  time: string
}

function arClock(ms: number): ArClock {
  const get = (type: Intl.DateTimeFormatPartTypes) => parts.formatToParts(ms).find((p) => p.type === type)?.value ?? ''
  return {
    day: `${get('year')}-${get('month')}-${get('day')}`,
    weekday: get('weekday').replace('.', ''),
    time: `${get('hour')}:${get('minute')}`,
  }
}

/** Fecha con zona horaria explícita ("Z" u offset). Sin ella la hora es ambigua y no se muestra. */
function parseZoned(value: string | null): number | null {
  if (!value || !/(Z|[+-]\d{2}:?\d{2})$/i.test(value.trim())) return null
  const ms = Date.parse(value)
  return Number.isNaN(ms) ? null : ms
}

const DAY_MS = 24 * 60 * 60 * 1000

/**
 * "las 21:00" si es hoy (hora argentina), "mañana a las 03:00" si es mañana, "el sáb 23:00" si es otro
 * día: las mismas palabras que la lista de días ("Hoy", "Mañana", "lun"). Con `sameDayAs`, si cae el
 * mismo día que esa otra hora, solo la hora ("desde mañana a las 03:00 hasta las 09:00").
 */
function whenAr(ms: number, nowMs: number, sameDayAs: number | null = null): string {
  const clock = arClock(ms)
  if (clock.day === arClock(nowMs).day || (sameDayAs !== null && clock.day === arClock(sameDayAs).day)) {
    return `las ${clock.time}`
  }
  if (clock.day === arClock(nowMs + DAY_MS).day) return `mañana a las ${clock.time}`
  return `el ${clock.weekday} ${clock.time}`
}

/**
 * Fin del aviso para mostrar: el SMN cierra sus avisos al último segundo del tramo (08:59:59), que se
 * lee como "08:59". Con segundos se redondea al minuto siguiente: "hasta las 09:00".
 */
function displayEnd(ms: number): number {
  return ms % MINUTE_MS === 0 ? ms : Math.ceil(ms / MINUTE_MS) * MINUTE_MS
}

/**
 * Vigencia del aviso en palabras ("hasta las 21:00", "desde las 18:00 hasta las 21:00"), o null
 * si la fuente no la trae o la trae sin zona horaria: no se inventa una hora.
 */
export function vigenciaText(alerta: SmnAlerta, nowMs: number): string | null {
  if (!Number.isFinite(nowMs)) return null
  const desde = parseZoned(alerta.fecha_desde)
  const rawHasta = parseZoned(alerta.fecha_hasta)
  const hasta = rawHasta === null ? null : displayEnd(rawHasta)
  const notStarted = desde !== null && desde > nowMs
  if (notStarted && hasta !== null) return `desde ${whenAr(desde, nowMs)} hasta ${whenAr(hasta, nowMs, desde)}`
  if (notStarted) return `desde ${whenAr(desde, nowMs)}`
  if (hasta !== null) return `hasta ${whenAr(hasta, nowMs)}`
  return null
}

/**
 * Si el aviso ya rige ("vigente") o todavía no empezó ("proximo"). Sin hora de inicio se lo toma como
 * vigente (el SMN lo publicó para ahora); sin hora de referencia válida no se dice nada.
 */
export function alertStatus(alerta: SmnAlerta, nowMs: number): 'vigente' | 'proximo' | null {
  if (!Number.isFinite(nowMs)) return null
  const desde = parseZoned(alerta.fecha_desde)
  return desde !== null && desde > nowMs ? 'proximo' : 'vigente'
}

/**
 * Una oración por aviso crítico, para la región viva: cuando los avisos llegan después del
 * pronóstico, nada en la pantalla anuncia que apareció algo grave. Vacío si no hay ninguno.
 */
export function alertSummary(alertas: SmnAlerta[], nowMs: number): string {
  return criticalAlertas(alertas)
    .map((alerta) => {
      const vigencia = vigenciaText(alerta, nowMs)
      return `Aviso ${alertLevel(alerta.nivel)} del SMN: ${alerta.tipo}${vigencia ? `, ${vigencia}` : ''}.`
    })
    .join(' ')
}
