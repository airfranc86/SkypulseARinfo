import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { distanceText, featuredQuake } from '../src/lib/sismoDestacado.ts'

// U01 de AUDITORIA-UX.md: la pantalla destacaba un M 3,0 y dejaba un M 6,0 de hacía 16 h más de tres pantallas abajo.

const AHORA = Date.parse('2026-12-31T05:00:00Z')
const haceHoras = (h: number) => new Date(AHORA - h * 3_600_000).toISOString()
const sismo = (id: string, magnitude: number, horas: number) => ({ id, magnitude, occurred_at: haceHoras(horas) })

test('el caso de la auditoría: gana el M 6,0 de hace 16 h y el M 3,0 queda como el último', () => {
  const r = featuredQuake([sismo('a', 3, 0.2), sismo('b', 6, 16), sismo('c', 4.6, 3)], AHORA)
  assert.equal(r?.event.id, 'b')
  assert.equal(r?.kind, 'strongest')
  assert.equal(r?.latest?.id, 'a')
  assert.equal(r?.urgent, false)
})

test('solo pulsa si el destacado tiene menos de 2 horas', () => {
  assert.equal(featuredQuake([sismo('a', 5, 1.9)], AHORA)?.urgent, true)
  assert.equal(featuredQuake([sismo('a', 5, 2.1)], AHORA)?.urgent, false)
  assert.equal(featuredQuake([sismo('a', 4.4, 0.1)], AHORA)?.urgent, false)
})

test('un fuerte reciente no tapa a uno mayor del mismo día', () => {
  assert.equal(featuredQuake([sismo('a', 4.5, 1), sismo('b', 6, 20)], AHORA)?.event.id, 'b')
})

test('a igual magnitud gana el más reciente, venga como venga la lista', () => {
  assert.equal(featuredQuake([sismo('viejo', 5, 20), sismo('nuevo', 5, 4)], AHORA)?.event.id, 'nuevo')
})

test('si el más fuerte es también el último, no se repite', () => {
  assert.equal(featuredQuake([sismo('a', 5, 1), sismo('b', 3, 2)], AHORA)?.latest, null)
})

test('sin M 4,5 en 24 h sigue el más reciente y se dice que no hubo fuertes', () => {
  const r = featuredQuake([sismo('a', 3, 1), sismo('b', 6.5, 25)], AHORA)
  assert.equal(r?.event.id, 'a')
  assert.equal(r?.kind, 'latest')
  assert.equal(r?.noStrongToday, true)
})

test('si la lista llegó cortada y no cubre 24 h, no se afirma que no hubo fuertes', () => {
  const cortada = Array.from({ length: 100 }, (_, i) => sismo(String(i), 3, i / 10))
  assert.equal(featuredQuake(cortada, AHORA)?.noStrongToday, false)
})

test('sin sismos no hay nada que destacar', () => {
  assert.equal(featuredQuake([], AHORA), null)
})

test('distanceText: la distancia nombra la ciudad, o "tu ubicación" con GPS sin ciudad cercana', () => {
  assert.equal(distanceText(1434.2, 'Córdoba'), 'a 1.434 km de Córdoba')
  assert.equal(distanceText(85.4, 'Mi ubicación'), 'a 85 km de tu ubicación')
})

test('la página muestra el destacado antes que la escala, los filtros y el mapa', () => {
  const pagina = readFileSync(new URL('../src/pages/Terremotos.tsx', import.meta.url), 'utf8')
  const orden = ['<FeaturedQuakeCard', '<MagnitudeScaleBar', '<EarthquakeFilters', '<EarthquakeMap'].map((s) => pagina.indexOf(s))
  assert.ok(orden.every((i) => i > 0), String(orden))
  assert.deepEqual(orden, [...orden].sort((a, b) => a - b))
})
