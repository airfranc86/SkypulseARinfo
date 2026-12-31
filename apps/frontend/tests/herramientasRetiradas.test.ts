import { TITULOS } from '../src/lib/metaPagina.ts'
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { TOOLS } from '../src/lib/toolRegistry.ts'
import { DATA_SOURCES } from '../src/data/dataSources.ts'
import { parseLocationSource } from '../src/lib/locationSource.ts'
import { parseObservedAt } from '../src/lib/metarDecode.ts'

// Mapa de presión, Cizalladura y Altitud de densidad se retiraron por decisión del dueño (2026-12-31): solo servían
// para una escuela de aviación. El código quedó en el commit 9a38d71 de main.

const read = (path: string) => readFileSync(new URL(path, import.meta.url), 'utf8')
const RETIRADAS = ['/mapa', '/cizalladura', '/altitud-de-densidad']

test('las tres herramientas retiradas no están en el menú, ni en las rutas, ni en los títulos', () => {
  for (const ruta of RETIRADAS) {
    assert.ok(!TOOLS.some((t) => t.path === ruta), ruta)
    assert.ok(!read('../src/App.tsx').includes(`path="${ruta}"`), ruta)
    assert.ok(!(ruta in TITULOS), ruta)
  }
  assert.ok(!DATA_SOURCES.some((s) => /isobara|cizalladura|densidad/i.test(`${s.title} ${s.summary}`)))
  assert.doesNotMatch(read('../vercel.json'), /github\.io/)
})

// Lo que otras páginas usaban de esas herramientas se mudó, no se borró.

test('parseLocationSource: solo gps, city y fallback; todo lo demás es desconocido', () => {
  for (const raw of ['gps', 'city', 'fallback']) assert.equal(parseLocationSource(raw), raw)
  for (const raw of [undefined, null, '', 'GPS', 1, {}]) assert.equal(parseLocationSource(raw), undefined, String(raw))
})

test('parseObservedAt: una hora sin zona es UTC; lo que no es una fecha da null', () => {
  assert.equal(parseObservedAt('2026-10-02T14:48:00')?.toISOString(), '2026-10-02T14:48:00.000Z')
  assert.equal(parseObservedAt('2026-10-02T11:48:00-03:00')?.toISOString(), '2026-10-02T14:48:00.000Z')
  for (const raw of [null, undefined, '', '  ', 'ayer']) assert.equal(parseObservedAt(raw), null, String(raw))
})
