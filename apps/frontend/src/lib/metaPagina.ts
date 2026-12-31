/**
 * What each route tells the browser tab and the search engines. The tools read their name and text from
 * `toolRegistry`, so the tab, the card and the search result never disagree.
 */
import { normalizarRuta } from './tituloPagina.ts'
import { TOOLS } from './toolRegistry.ts'

const ORIGEN = 'https://skypulse-ar.vercel.app'

/** Toda ruta real debe estar acá: lo que no figura lleva el título del 404. */
export const TITULOS: Readonly<Record<string, string>> = {
  '/': 'SkyPulse — Inicio',
  ...Object.fromEntries(TOOLS.map((tool) => [tool.path, `SkyPulse — ${tool.title}`])),
  '/alertas': 'SkyPulse — Avisos de tormenta',
  '/privacidad': 'SkyPulse — Política de privacidad',
  '/datos': 'SkyPulse — De dónde salen los datos',
  '/preguntale': 'SkyPulse — Preguntale a Mora',
}

const DESCRIPCION_INICIO =
  'El tiempo en tu ciudad y qué conviene hacer hoy: lluvia, deporte, ropa, auto, sismos, volcanes e incendios en Argentina.'

const DESCRIPCIONES: Readonly<Record<string, string>> = {
  '/': DESCRIPCION_INICIO,
  ...Object.fromEntries(TOOLS.map((tool) => [tool.path, `${tool.title}: ${tool.description}`])),
  '/alertas': 'Avisos de tormenta gratis en tu celular para tu ciudad de Argentina. Los activás y desactivás cuando quieras.',
  '/privacidad': 'Qué datos usa SkyPulse, para qué los usa y cómo pedir que se borren.',
  '/datos': 'De dónde salen los datos de cada herramienta de SkyPulse y cada cuánto se actualizan.',
}

export function descripcionDeRuta(pathname: string): string {
  return DESCRIPCIONES[normalizarRuta(pathname)] ?? DESCRIPCION_INICIO
}

/** La dirección única de la página, o null si no existe (404) o no es pública. */
export function canonicaDeRuta(pathname: string): string | null {
  const ruta = normalizarRuta(pathname)
  return ruta in DESCRIPCIONES ? `${ORIGEN}${ruta}` : null
}
