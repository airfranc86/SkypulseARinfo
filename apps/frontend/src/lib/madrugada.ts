import type { HourlyEntry } from './api.ts'

/**
 * La madrugada (de 0 a 6 h) no cuenta en deporte, ropa ni auto. El puntaje ya viene así del backend
 * (`app/services/madrugada.py`); acá está lo que decide o escribe la pantalla.
 */
export const MADRUGADA_NOTE = 'No contamos la madrugada (de 0 a 6 h). El pronóstico completo está en Previsión.'

/** Franjas de 3 h que caen en la madrugada: la etiqueta es la hora en que terminan. */
const MADRUGADA_SLOTS: readonly string[] = ['03:00', '06:00']

/** Códigos WMO de tormenta y granizo: los mismos que `_STORM_WMO_CODES` de calculators.py. */
const STORM_WMO_CODES: readonly number[] = [95, 96, 99]

type StormSlot = Pick<HourlyEntry, 'hour_label' | 'weather_code' | 'convective_risk'>

/** Cuatro franjas de 3 h: las 12 h que mira el puntaje de deporte (`_SPORT_OUTLOOK_HOURS` del backend). */
const STORM_SLOTS = 4

/**
 * Si viene una tormenta (o riesgo convectivo alto) en las próximas 12 h, sin contar la madrugada.
 * `slots` arranca en la franja en curso. Con `fromHour` (consulta de madrugada) las 12 h corren desde esa hora.
 */
export function stormAhead(slots: readonly StormSlot[] | undefined, fromHour?: string | null): boolean {
  const all = slots ?? []
  const start = fromHour ? all.findIndex(s => s.hour_label === fromHour) + 1 : 0
  return all.slice(start, start + STORM_SLOTS).some(
    s =>
      !MADRUGADA_SLOTS.includes(s.hour_label) &&
      ((s.weather_code !== null && STORM_WMO_CODES.includes(s.weather_code)) ||
        s.convective_risk === 'high' ||
        s.convective_risk === 'severe'),
  )
}

/** "Para las 06:00 de hoy" si se consultó de madrugada; null si el resultado es para ahora. */
export function fromHourText(fromHour: string | null | undefined): string | null {
  return fromHour ? `Para las ${fromHour} de hoy` : null
}
