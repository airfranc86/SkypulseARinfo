import { useEffect } from 'react'
import { useLocation } from 'react-router-dom'
import { leerConfigAsistente } from '@/lib/asistente/config'
import { TITULOS, canonicaDeRuta, descripcionDeRuta } from '@/lib/metaPagina'
import { tituloDeRuta } from '@/lib/tituloPagina'

const NOT_FOUND_TITLE = 'SkyPulse — 404 · Visibilidad nula'

/**
 * Rutas que solo existen con un interruptor encendido. Con el interruptor apagado la ruta no se registra (cae en
 * el 404) y la pestaña tampoco debe delatarla: lleva el título del 404. La regla (pura, con pruebas) está en
 * `lib/tituloPagina.ts`; `react-router` ignora mayúsculas y la barra final y ahí el lookup también.
 * `/preguntale` (la galería de la mascota) solo existe en el servidor de desarrollo y con la bandera del asistente.
 */
const RUTAS_CON_BANDERA = new Set(['/preguntale'])
const GALERIA_VISIBLE = leerConfigAsistente(import.meta.env).visible && import.meta.env.DEV

/** La descripción de `index.html` es la de Inicio; acá se cambia por la de la página que se abre. */
function escribirMeta(pathname: string): void {
  document.querySelector('meta[name="description"]')?.setAttribute('content', descripcionDeRuta(pathname))
  const canonica = canonicaDeRuta(pathname)
  let enlace = document.querySelector<HTMLLinkElement>('link[rel="canonical"]')
  if (canonica === null) {
    enlace?.remove()
    return
  }
  if (!enlace) {
    enlace = document.createElement('link')
    enlace.rel = 'canonical'
    document.head.append(enlace)
  }
  enlace.href = canonica
}

export function usePageTitle(): void {
  const location = useLocation()

  useEffect(() => {
    document.title = tituloDeRuta(location.pathname, TITULOS, NOT_FOUND_TITLE, RUTAS_CON_BANDERA, GALERIA_VISIBLE)
    escribirMeta(location.pathname)
  }, [location.pathname])
}
