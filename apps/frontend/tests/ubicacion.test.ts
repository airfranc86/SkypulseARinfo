import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { mayRefreshGps, showsFallbackNotice } from '../src/lib/ubicacion.ts'

// U03 y U04 de AUDITORIA-UX.md: el GPS pisaba la ciudad elegida y la app pedía permiso al abrirse, en cada carga.

test('solo se actualiza sola la ubicación de quien eligió el GPS y ya dio permiso', () => {
  assert.equal(mayRefreshGps('gps', 'granted'), true)
})

test('la ciudad elegida, la de por defecto y las entradas viejas nunca se reemplazan solas', () => {
  for (const source of ['city', 'fallback', undefined] as const) assert.equal(mayRefreshGps(source, 'granted'), false, String(source))
})

test('sin permiso vigente no se intenta: evita que el navegador pregunte sin que la persona toque nada', () => {
  for (const permission of ['prompt', 'denied', null] as const) assert.equal(mayRefreshGps('gps', permission), false, String(permission))
})

test('el aviso de ciudad por defecto sale en las páginas que dependen de la ciudad, y en Inicio lo pone su tarjeta', () => {
  for (const path of ['/prevision', '/tender-ropa', '/hacer-deporte', '/lavar-auto', '/terremotos', '/incendios', '/niebla', '/cota-de-nieve', '/terremotos/']) {
    assert.equal(showsFallbackNotice(path), true, path)
  }
  for (const path of ['/', '/nubes', '/volcanes', '/metar', '/alertas', '/privacidad']) assert.equal(showsFallbackNotice(path), false, path)
})

test('el hook no pide la ubicación al montar: consulta el permiso y descarta un GPS que llega tarde', () => {
  const hook = readFileSync(new URL('../src/hooks/useLocation.ts', import.meta.url), 'utf8')
  assert.match(hook, /permissions/)
  assert.match(hook, /mayRefreshGps\(/)
  assert.match(hook, /requestId\.current !== id/)
})

test('en la primera visita "Cambiar ciudad" se lee una sola vez: en el aviso, no también en la tarjeta', () => {
  const tarjeta = readFileSync(new URL('../src/components/landing/NowCard.tsx', import.meta.url), 'utf8')
  assert.match(tarjeta, /<CityButton label=\{location\?\.label \?\? null\} showAction=\{!notice\} \/>/)
  assert.match(tarjeta, /\{showAction && CHANGE_CITY_LABEL\}/)
})
