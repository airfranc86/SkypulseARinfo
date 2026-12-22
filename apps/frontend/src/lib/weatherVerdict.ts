import type { HourlyEntry, SmnAlerta } from '@/lib/api'
import { addDays, arDateKey } from './dates.ts'
import { alertLevel, headlineAlertas, vigenciaText, type HeadlineLevel } from './smnAlertas.ts'
import { windAbbrEs } from './forecastRow.ts'
import { describeWeatherIcon } from './weatherLabels.ts'

/**
 * Lluvia = más de 0,1 mm en el tramo. Es el mismo umbral con el que el backend arma
 * `rain_today.has_rain_today` (dashboard_builder). No se usa `precip_prob` de las
 * entradas horarias: es la probabilidad de que llueva, no lo que se prevé que caiga,
 * y el veredicto se arma con los milímetros.
 */
export const RAIN_MM = 0.1

/** Ráfaga que merece aviso: el mismo umbral con el que la tira horaria ya marcaba las fuertes. */
export const GUST_KMH = 40

/**
 * Clases de intensidad de lluvia (AMS / NWS), en mm por hora: débil hasta 2,5; moderada de 2,5
 * a 7,6; fuerte por encima de 7,6.
 */
export const LIGHT_RAIN_MAX_MM_H = 2.5
export const MODERATE_RAIN_MAX_MM_H = 7.6

const MIN_SLOT_HOURS = 0.25
const MAX_SLOT_HOURS = 6
/** Argentina está en UTC-3 todo el año (sin horario de verano). */
const AR_OFFSET_S = 3 * 3600

/** Espacio de no separación: que "4 mm" o "a las 17:00" no se partan entre dos renglones. */
const NBSP = String.fromCharCode(0xa0)

export type VerdictTone = 'rain' | 'clear' | 'wind' | 'storm' | 'alert'
export type RainIntensity = 'débil' | 'moderada' | 'fuerte'

/** Un tramo de una línea del veredicto; `fact` marca los datos duros (hora, cantidad, velocidad). */
export interface VerdictSegment {
  text: string
  fact?: boolean
}

export interface VerdictLine {
  tone: VerdictTone
  /** Texto plano de la línea (lo que se anuncia): es la unión de `segments`. */
  text: string
  segments: VerdictSegment[]
  /** Nivel del aviso, solo en las líneas de tono "alert": define el color y el ícono. */
  level?: HeadlineLevel
}

type LinePart = string | { fact: string }

const fact = (text: string): LinePart => ({ fact: text })

function line(tone: VerdictTone, ...parts: LinePart[]): VerdictLine {
  const segments = parts.map((part): VerdictSegment => (typeof part === 'string' ? { text: part } : { text: part.fact, fact: true }))
  return { tone, text: segments.map((segment) => segment.text).join(''), segments }
}

export interface RainRun {
  date: string
  from: string
  to: string
  totalMm: number
  /** Mayor intensidad horaria de una franja del tramo. */
  peakMmPerHour: number
  intensity: RainIntensity
  /** El tramo ya está en curso a la hora de referencia. */
  startsNow: boolean
}

export function isRainy(entry: HourlyEntry): boolean {
  return (entry.precip_mm ?? 0) > RAIN_MM
}

/** Códigos WMO de tormenta y granizo: el mismo conjunto que `_STORM_WMO_CODES` del backend. */
const STORM_WMO_CODES: ReadonlyArray<number | null> = [95, 96, 99]

const hasStormCode = (entry: HourlyEntry): boolean => STORM_WMO_CODES.includes(entry.weather_code)

/**
 * Riesgo de tormentas de una franja, o null. `convective_risk` mide solo la energía disponible (CAPE):
 * sin lluvia ni tormenta prevista en la misma franja no hay nada que anunciar.
 */
export function stormRisk(entry: HourlyEntry): 'alto' | 'severo' | null {
  if (!isRainy(entry) && !hasStormCode(entry)) return null
  if (entry.convective_risk === 'severe') return 'severo'
  return entry.convective_risk === 'high' ? 'alto' : null
}

/** Ícono de la tarjeta de una franja: la tormenta, también cuando el titular la anuncia por riesgo. */
export function slotIcon(entry: HourlyEntry): string {
  return stormRisk(entry) !== null && !hasStormCode(entry) ? 'thunderstorms' : entry.icon
}

/** Nombre de la franja para el lector de pantalla. El riesgo se suma al ícono de tormenta: solo, taparía el granizo. */
export function slotLabel(entry: HourlyEntry): string | undefined {
  const sky = describeWeatherIcon(entry.icon) ?? undefined
  const risk = stormRisk(entry)
  if (risk === null) return sky
  const text = `Riesgo ${risk} de tormentas`
  return hasStormCode(entry) && sky ? `${sky}. ${text}` : text
}

/** Clase de intensidad de una lluvia de `mmPerHour` mm/h. */
export function rainIntensity(mmPerHour: number): RainIntensity {
  if (mmPerHour > MODERATE_RAIN_MAX_MM_H) return 'fuerte'
  if (mmPerHour >= LIGHT_RAIN_MAX_MM_H) return 'moderada'
  return 'débil'
}

/**
 * Horas que cubre la franja `index`: hoy son 3 h (el backend arma franjas de 3 h con Open-Meteo), pero
 * puede haber franjas de 1 h. Se infiere de la distancia al vecino (la última usa el paso anterior)
 * para convertir milímetros en mm/h.
 */
export function slotHours(entries: HourlyEntry[], index: number): number {
  const current = entries[index]
  const next = entries[index + 1]
  const previous = entries[index - 1]
  const seconds = next
    ? next.timestamp - current.timestamp
    : previous
      ? current.timestamp - previous.timestamp
      : 3600
  const hours = seconds / 3600
  if (!Number.isFinite(hours) || hours <= 0) return 1
  return Math.min(Math.max(hours, MIN_SLOT_HOURS), MAX_SLOT_HOURS)
}

/**
 * Una entrada horaria con su horario real. El backend la nombra por la hora en que cierra (`timestamp`,
 * `hour_label`), pero su lluvia, ráfaga y riesgo son de las horas previas.
 */
export interface Slot extends HourlyEntry {
  /** Cuándo empieza (epoch, segundos). */
  start: number
  /** Hora en que empieza, "21:00". */
  from: string
  /** Hora en que cierra; la medianoche es "24:00", porque la franja es del día que termina. */
  to: string
}

/** Las entradas con su horario real; `date` pasa a ser el día en que la franja empieza. */
export function toSlots(entries: HourlyEntry[]): Slot[] {
  return entries.map((entry, index) => {
    const start = entry.timestamp - slotHours(entries, index) * 3600
    const local = new Date((start - AR_OFFSET_S) * 1000).toISOString()
    return {
      ...entry,
      start,
      date: local.slice(0, 10),
      from: local.slice(11, 16),
      to: entry.hour_label === '00:00' ? '24:00' : entry.hour_label,
    }
  })
}

/** "18–24 h", sin cortes de renglón: el U+2060 evita el que el navegador permite después del guion. */
const hoursRange = (from: string, to: string): string => `${from.slice(0, 2)}–\u2060${to.slice(0, 2)}${NBSP}h`

/** "21–24 h": el horario de una franja en su tarjeta. */
export const slotRange = (slot: Slot): string => hoursRange(slot.from, slot.to)

/** La franja ya empezó a la hora de referencia. */
export const hasStarted = (slot: Slot, nowMs: number): boolean => slot.start * 1000 <= nowMs

/** Entradas que todavía no cerraron, desde la que está en curso. Sin hora de referencia válida, todas. */
export function entriesFromNow<T extends HourlyEntry>(entries: T[], nowMs: number): T[] {
  if (!Number.isFinite(nowMs)) return entries
  return entries.filter((entry) => entry.timestamp * 1000 > nowMs)
}

/** Tramos consecutivos con lluvia dentro de una lista ordenada de franjas. */
export function rainRuns(slots: Slot[], nowMs: number): RainRun[] {
  const runs: RainRun[] = []
  let open: RainRun | null = null
  slots.forEach((slot) => {
    if (!isRainy(slot)) {
      open = null
      return
    }
    const mm = slot.precip_mm ?? 0
    const rate = (mm * 3600) / (slot.timestamp - slot.start)
    if (open && open.date === slot.date) {
      open.to = slot.to
      open.totalMm += mm
      open.peakMmPerHour = Math.max(open.peakMmPerHour, rate)
      open.intensity = rainIntensity(open.peakMmPerHour)
    } else {
      open = {
        date: slot.date,
        from: slot.from,
        to: slot.to,
        totalMm: mm,
        peakMmPerHour: rate,
        intensity: rainIntensity(rate),
        startsNow: hasStarted(slot, nowMs),
      }
      runs.push(open)
    }
  })
  return runs
}

/** "14–17 h" o "14–17 h · 21–22 h". Con más de dos tramos, los dos primeros y "…". */
export function rainWindowLabel(slots: Slot[]): string | null {
  const runs = rainRuns(slots, Number.NaN)
  if (runs.length === 0) return null
  const shown = runs.slice(0, 2).map((run) => hoursRange(run.from, run.to)).join(' · ')
  return runs.length > 2 ? `${shown} …` : shown
}

/** Ventanas de lluvia por fecha, para la pastilla de cada día (solo hay horas de hoy y mañana). */
export function rainWindowsByDate(slots: Slot[]): Record<string, string> {
  const byDate = new Map<string, Slot[]>()
  for (const entry of slots) {
    const list = byDate.get(entry.date)
    if (list) list.push(entry)
    else byDate.set(entry.date, [entry])
  }
  const out: Record<string, string> = {}
  for (const [date, list] of byDate) {
    const label = rainWindowLabel(list)
    if (label) out[date] = label
  }
  return out
}

/**
 * La ráfaga más fuerte de cada día, solo cuando pasa GUST_KMH: el mismo umbral con que el veredicto
 * las menciona, así la fila del día y el encabezado dicen el mismo número.
 */
export function gustsByDate(entries: HourlyEntry[]): Record<string, number> {
  const out: Record<string, number> = {}
  for (const entry of entries) {
    const gust = entry.wind_gusts_kmh
    if (typeof gust !== 'number' || !Number.isFinite(gust) || gust <= GUST_KMH) continue
    out[entry.date] = Math.max(out[entry.date] ?? 0, Math.round(gust))
  }
  return out
}

/** Cantidad de lluvia en palabras: "< 1 mm", "3 mm", "12 mm". */
export function formatMm(mm: number): string {
  if (mm < 1) return `<${NBSP}1${NBSP}mm`
  return `${Math.round(mm).toLocaleString('es-AR')}${NBSP}mm`
}

function dayPrefix(date: string, baseDate: string): string {
  return date === baseDate ? '' : ' mañana'
}

/** "≈ 4 mm" o "menos de 1 mm": nunca "≈ < 1 mm". */
function approxAmount(mm: number): string {
  return mm < 1 ? `menos de 1${NBSP}mm` : `≈${NBSP}${formatMm(mm)}`
}

/** El horario de un tramo: "de 15:00 a 18:00", o "hasta las 18:00" si ya empezó (el dato no dice en qué momento). */
function whenText({ from, to }: { from: string; to: string }, started: boolean): string {
  return started ? `hasta las${NBSP}${to}` : `de${NBSP}${from} a${NBSP}${to}`
}

/** El tramo con más agua; a igual cantidad, el más próximo. */
function strongest(runs: RainRun[]): RainRun {
  return runs.reduce((a, b) => (b.totalMm > a.totalMm ? b : a))
}

/**
 * Fin del horizonte del titular: las 00:00 de pasado mañana en hora argentina, o sea hoy y mañana
 * completos. El offset es fijo (ver `AR_OFFSET_S`).
 */
function horizonEndMs(baseDate: string): number {
  return Date.parse(`${addDays(baseDate, 2)}T00:00:00-03:00`)
}

/** Línea del aviso que encabeza el veredicto: "Aviso rojo del SMN: Tormentas · hasta las 21:00". */
function alertLine(alerta: SmnAlerta, others: number, nowMs: number): VerdictLine {
  const level = alertLevel(alerta.nivel) as HeadlineLevel
  const vigencia = vigenciaText(alerta, nowMs)
  const parts: LinePart[] = [`Aviso ${level} del SMN: `, fact(alerta.tipo)]
  if (vigencia) parts.push(' · ', fact(keepTogether(vigencia)))
  if (others > 0) parts.push(` · +${others} ${others === 1 ? 'aviso' : 'avisos'} más`)
  return { ...line('alert', ...parts), level }
}

/** Que "hasta las 21:00", "mañana a las 03:00" o "hasta el sáb 23:00" no se partan entre dos renglones. */
function keepTogether(text: string): string {
  return text
    .replaceAll('mañana a ', `mañana${NBSP}a${NBSP}`)
    .replaceAll('las ', `las${NBSP}`).replace(/\b(lun|mar|mié|jue|vie|sáb|dom) /g, `$1${NBSP}`)
}

/**
 * Lo que viene hoy y mañana (hasta las 00:00 de pasado mañana), en hechos: hora, cantidad e intensidad. Sin porcentajes ni
 * promesas: si el dato no alcanza para decirlo, no se dice.
 *
 * El titular lo manda la gravedad, no el orden en que se calcula cada cosa:
 * 1. Un aviso crítico (naranja o rojo) del SMN que no venció y empieza antes del fin de mañana: es
 *    el titular y **no hay línea de lluvia**. El aviso y el modelo son fuentes distintas y pueden
 *    contradecirse ("Sin lluvia prevista" bajo un aviso de tormentas severas): con un aviso crítico
 *    el héroe habla solo por el aviso, más las ráfagas y el riesgo de tormentas del modelo. Un aviso
 *    crítico es una advertencia de gravedad: no se tapa con el pronóstico. Si además hay amarillos,
 *    no se repiten acá (quedan en el bloque del SMN).
 * 1b. Sin críticos, los avisos amarillos no ocultan nada: manda nuestro pronóstico y el amarillo va
 *    al final, como una sola línea secundaria de contexto.
 * 2. Sin aviso, un riesgo alto o severo de tormentas (ver `stormRisk`) encabeza; la lluvia prevista lo acompaña, pero
 *    no se le pone debajo un "sin lluvia" ni un "llovizna posible".
 * 3. Sin nada de eso, la lluvia: el titular es el tramo más fuerte (una llovizna previa no puede
 *    tapar un chaparrón posterior) y una segunda línea nombra al siguiente.
 *
 * @param drizzleHint el backend marcó "Llovizna posible" (humedad y nubosidad altas sin lluvia medida)
 * @param alertas avisos vigentes del SMN
 * @param windDirByDate de dónde viene el viento dominante de cada día (grados), por fecha: las
 *   horas no traen dirección, así que la ráfaga dice la del día. Sin dato, la línea no la nombra.
 */
export function buildVerdict(
  entries: HourlyEntry[],
  nowMs: number,
  drizzleHint: boolean,
  alertas: SmnAlerta[] = [],
  windDirByDate: Record<string, number | null | undefined> = {},
): VerdictLine[] {
  // "Mañana" se cuenta desde el día argentino de la hora de referencia, no desde la primera franja.
  const fromNow = entriesFromNow(toSlots(entries), nowMs)
  const baseDate = Number.isFinite(nowMs) ? arDateKey(nowMs) : (fromNow[0]?.date ?? '')
  const horizon = Number.isFinite(nowMs) ? horizonEndMs(baseDate) : Number.POSITIVE_INFINITY

  const inHorizon = headlineAlertas(alertas, nowMs, horizon)
  const critical = inHorizon.filter((alerta) => alertLevel(alerta.nivel) !== 'amarillo')
  const yellow = inHorizon.filter((alerta) => alertLevel(alerta.nivel) === 'amarillo')
  const criticalLines = critical.length > 0 ? [alertLine(critical[0], critical.length - 1, nowMs)] : []
  // Con críticos no se repiten los amarillos; sin ellos, el amarillo cierra el veredicto.
  const yellowLines = critical.length === 0 && yellow.length > 0 ? [alertLine(yellow[0], yellow.length - 1, nowMs)] : []

  const ahead = fromNow.filter((slot) => slot.start * 1000 < horizon)
  if (ahead.length === 0) return [...criticalLines, ...yellowLines]

  const lines: VerdictLine[] = [...criticalLines]

  const storm = ahead.find((entry) => stormRisk(entry) !== null)
  if (storm) lines.push(stormLine(storm, nowMs, baseDate))

  // Con un aviso crítico no hay línea de lluvia (ver arriba).
  if (critical.length === 0) {
    lines.push(...rainOrClearLines({ ahead, nowMs, horizon, baseDate, stormDue: storm !== undefined, drizzleHint, yellow }))
  }

  if (!storm) {
    const gust = gustLine(ahead, nowMs, windDirByDate, baseDate)
    if (gust) lines.push(gust)
  }

  return [...lines, ...yellowLines]
}

/** "Riesgo alto|severo de tormentas [mañana] de 15:00 a 18:00", del modelo. */
function stormLine(storm: Slot, nowMs: number, baseDate: string): VerdictLine {
  const when = whenText(storm, hasStarted(storm, nowMs))
  return line('storm', `Riesgo ${stormRisk(storm)} de tormentas${dayPrefix(storm.date, baseDate)} `, fact(when))
}

/** El aviso habla de tormentas o lluvias: lo que el "sin lluvia" del modelo no puede desmentir en silencio. */
const avisaLluvia = (alerta: SmnAlerta): boolean => /tormenta|lluvia/i.test(alerta.tipo)

interface LluviaOContexto {
  ahead: Slot[]
  nowMs: number
  horizon: number
  baseDate: string
  /** Ya hay una línea de riesgo de tormentas: no se le pone debajo un "sin lluvia" ni un "llovizna posible". */
  stormDue: boolean
  drizzleHint: boolean
  /** Avisos amarillos dentro del horizonte (los críticos quitan la línea de lluvia). */
  yellow: SmnAlerta[]
}

/** El tramo de lluvia más fuerte y el siguiente; sin lluvia (y sin tormenta), "sin lluvia" o "llovizna posible". */
function rainOrClearLines(ctx: LluviaOContexto): VerdictLine[] {
  const runs = rainRuns(ctx.ahead, ctx.nowMs)
  if (runs.length > 0) return rainLines(runs, ctx.baseDate)
  return ctx.stormDue ? [] : [noRainLine(ctx)]
}

function rainLines(runs: RainRun[], baseDate: string): VerdictLine[] {
  const main = strongest(runs)
  const lines = [
    line(
      'rain',
      `Lluvia ${main.intensity} prevista${dayPrefix(main.date, baseDate)} `,
      fact(whenText(main, main.startsNow)),
      ' · ',
      fact(approxAmount(main.totalMm)),
      ' en total',
    ),
  ]
  const others = runs.filter((run) => run !== main)
  if (others.length > 0) {
    const next = strongest(others)
    const when = runs.indexOf(next) < runs.indexOf(main) ? 'Antes' : 'Después'
    lines.push(
      line(
        'rain',
        `${when}: lluvia ${next.intensity}${dayPrefix(next.date, baseDate)} `,
        fact(whenText(next, next.startsNow)),
        ' · ',
        fact(approxAmount(next.totalMm)),
      ),
    )
  }
  return lines
}

function noRainLine({ ahead, horizon, drizzleHint, yellow }: LluviaOContexto): VerdictLine {
  if (drizzleHint) return line('rain', 'Llovizna posible, sin lluvia medida en el pronóstico')
  // "Hoy ni mañana" solo si las franjas cubren hasta el fin de mañana; si no, no se promete más de lo que hay.
  const coverageEnd = ahead[ahead.length - 1].timestamp * 1000
  const horizonText = coverageEnd >= horizon ? 'hoy ni mañana' : 'en las próximas horas'
  // Bajo un aviso amarillo de tormentas o lluvias, "sin lluvia" a secas contradiría al SMN: se atribuye al modelo.
  const sinLluvia = yellow.some(avisaLluvia) ? 'El modelo no marca lluvia' : 'Sin lluvia prevista'
  return line('clear', `${sinLluvia} ${horizonText}`)
}

/** "Ráfagas de hasta 55 km/h del NE [mañana] de 15:00 a 18:00" con la mayor ráfaga; null si ninguna pasa el umbral. */
function gustLine(
  ahead: Slot[],
  nowMs: number,
  windDirByDate: Record<string, number | null | undefined>,
  baseDate: string,
): VerdictLine | null {
  const gusty = ahead.filter((entry) => (entry.wind_gusts_kmh ?? 0) > GUST_KMH)
  if (gusty.length === 0) return null
  const top = gusty.reduce((a, b) => ((b.wind_gusts_kmh ?? 0) > (a.wind_gusts_kmh ?? 0) ? b : a))
  const from = windAbbrEs(windDirByDate[top.date])
  return line(
    'wind',
    'Ráfagas de hasta ',
    fact(`${Math.round(top.wind_gusts_kmh ?? 0)}${NBSP}km/h`),
    `${from ? ` del${NBSP}${from}` : ''}${dayPrefix(top.date, baseDate)} `,
    fact(whenText(top, hasStarted(top, nowMs))),
  )
}
