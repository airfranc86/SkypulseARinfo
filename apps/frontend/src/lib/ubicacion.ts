/** Reglas de la ubicación (AUDITORIA-UX.md, U03 y U04). Módulo puro para poder probarlo con `node --test`. */
import type { LocationSource } from './locationSource.ts'

/**
 * ¿Se puede actualizar sola la ubicación al abrir la app? Solo si la persona eligió el GPS y el permiso sigue dado: la ciudad
 * elegida siempre manda, y pedir el permiso queda para cuando toca el botón. `null` = el navegador no informa el permiso.
 */
export function mayRefreshGps(source: LocationSource | undefined, permission: PermissionState | null): boolean {
  return source === 'gps' && permission === 'granted'
}

/** Páginas cuyo contenido depende de la ciudad. Inicio no está: el aviso lo muestra su propia tarjeta. */
const CITY_PAGES = new Set([
  '/prevision', '/tender-ropa', '/hacer-deporte', '/lavar-auto', '/cota-de-nieve', '/terremotos', '/incendios', '/niebla',
])

export function showsFallbackNotice(pathname: string): boolean {
  return CITY_PAGES.has(pathname.replace(/\/+$/, ''))
}
