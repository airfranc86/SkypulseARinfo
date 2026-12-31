import { formatNumber } from './formato.ts'

/** Touch area of a map point (WCAG 2.5.8). The dot is smaller, so nearby quakes stay apart to the eye. */
export const QUAKE_TARGET_PX = 24

export const quakeDotPx = (selected: boolean): number => (selected ? 22 : 14)

/** El lugar en español: "10km NW of San Juan, Argentina" → "10km NO de San Juan, Argentina". */
export function translatePlace(raw: string): string {
  return raw
    // Dirección compuesta primero (orden importa: NW antes de W); NE, SE, N, S y E son iguales en español.
    .replace(/\bNW\b/g, 'NO')
    .replace(/\bSW\b/g, 'SO')
    .replace(/\bW\b/g, 'O')
    .replace(/\bof\b/g, 'de')
}

/** The name of a map point for the tooltip and the screen reader. */
export function quakeMarkerLabel({ magnitude, place }: { magnitude: number; place: string }): string {
  return `Sismo de magnitud ${formatNumber(magnitude, 1)}, ${translatePlace(place)}`
}
