/** Cómo se obtuvo la ubicación: GPS, ciudad elegida por la persona, o el valor por defecto de la app. */
export type LocationSource = 'gps' | 'city' | 'fallback'

/** Lee el origen guardado; las entradas viejas (sin `source`) o inválidas quedan como desconocidas (undefined). */
export function parseLocationSource(raw: unknown): LocationSource | undefined {
  return raw === 'gps' || raw === 'city' || raw === 'fallback' ? raw : undefined
}
