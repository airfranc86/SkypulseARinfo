/** Pure helpers of the Sun and Moon day line. */

/** A stretch of the day, both ends as a share of it (0 = 00:00, 1 = 24:00). */
export type DaySegment = [from: number, to: number]

/** Share of the day of an "HH:MM" time. */
export function dayFraction(time: string): number {
  const [hours, minutes] = time.split(':').map(Number)
  return (hours * 60 + minutes) / 1440
}

/**
 * The stretches of today a body spends above the horizon. Setting before rising means it was already up at
 * midnight and comes back later, so there are two.
 */
export function upSegments(rise: string | null, set: string | null, isUpNow: boolean): DaySegment[] {
  if (rise && set) {
    const from = dayFraction(rise)
    const to = dayFraction(set)
    return from < to ? [[from, to]] : [[0, to], [from, 1]]
  }
  if (rise) return [[dayFraction(rise), 1]]
  if (set) return [[0, dayFraction(set)]]
  return isUpNow ? [[0, 1]] : []
}

/** Today's rise and set in the order they happen, saying so when one does not happen today. */
export function riseSetText(rise: string | null, set: string | null): string {
  const sale = `Sale ${rise}`
  const sePone = `Se pone ${set}`
  if (rise && set) return dayFraction(rise) < dayFraction(set) ? `${sale} · ${sePone}` : `${sePone} · ${sale}`
  if (rise) return `${sale} · Hoy no se pone`
  if (set) return `${sePone} · Hoy no sale`
  return 'Hoy no sale ni se pone'
}

/** The server's daylight text; before dawn it does not say what rises, which here could also be the Moon. */
export function daylightHeadline(label: string): string {
  return label.replace(/^Sale en /, 'El Sol sale en ')
}
