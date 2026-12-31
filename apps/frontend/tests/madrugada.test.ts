import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { MADRUGADA_NOTE, fromHourText, stormOutsideMadrugada } from '../src/lib/madrugada.ts'

// La hora de cada franja es la del final: "03:00" va de 0 a 3 h y "06:00" de 3 a 6 h.
const slot = (hour_label: string, weather_code: number | null, convective_risk: 'high' | 'severe' | 'low' | null = null) =>
  ({ hour_label, weather_code, convective_risk })

test('una tormenta de madrugada no bloquea el deporte', () => {
  assert.equal(stormOutsideMadrugada([slot('21:00', 0), slot('03:00', 95), slot('06:00', 96, 'severe'), slot('09:00', 1)]), false)
})

test('una tormenta de día o de noche sí lo bloquea', () => {
  assert.equal(stormOutsideMadrugada([slot('15:00', 95)]), true)
  assert.equal(stormOutsideMadrugada([slot('09:00', null, 'high')]), true)
  assert.equal(stormOutsideMadrugada([slot('00:00', 99)]), true) // de 21 a 24 h
})

test('sin franjas no se inventa una tormenta', () => {
  assert.equal(stormOutsideMadrugada(undefined), false)
})

test('de madrugada la tarjeta dice para qué hora vale', () => {
  assert.equal(fromHourText('06:00'), 'Para las 06:00 de hoy')
  assert.equal(fromHourText(null), null)
  assert.equal(fromHourText(undefined), null)
})

test('las tres pantallas explican que la madrugada no cuenta', () => {
  assert.match(MADRUGADA_NOTE, /madrugada/)
  for (const page of ['HacerDeporte', 'TenderRopa', 'LavarCoche']) {
    assert.match(readFileSync(new URL(`../src/pages/${page}.tsx`, import.meta.url), 'utf8'), /<MadrugadaNote \/>/, page)
  }
})
