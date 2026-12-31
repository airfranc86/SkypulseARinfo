import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { QUAKE_TARGET_PX, quakeDotPx, quakeMarkerLabel, translatePlace } from '../src/lib/sismoMapa.ts'

test('a map point says its magnitude and place', () => {
  assert.equal(quakeMarkerLabel({ magnitude: 6, place: 'JUJUY, ARGENTINA' }), 'Sismo de magnitud 6,0, JUJUY, ARGENTINA')
})

test('the touch area is 24 px even when the dot is smaller', () => {
  assert.equal(QUAKE_TARGET_PX, 24)
  assert.ok(quakeDotPx(false) < quakeDotPx(true))
  assert.ok(quakeDotPx(true) <= QUAKE_TARGET_PX)
})

test('places in English are still translated', () => {
  assert.match(translatePlace('10 km N of San Juan'), /de San Juan/)
})

test('the map uses the label as title and alt', () => {
  const source = readFileSync(new URL('../src/components/ui/EarthquakeMap.tsx', import.meta.url), 'utf8')
  assert.match(source, /title=\{quakeMarkerLabel\(ev\)\}/)
  assert.match(source, /alt=\{quakeMarkerLabel\(ev\)\}/)
})
