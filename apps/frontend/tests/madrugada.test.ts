import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { MADRUGADA_NOTE, fromHourText, stormAhead } from '../src/lib/madrugada.ts'

// La hora de cada franja es la del final: "03:00" va de 0 a 3 h y "06:00" de 3 a 6 h.
const slot = (hour_label: string, weather_code: number | null, convective_risk: 'high' | 'severe' | 'low' | null = null) =>
  ({ hour_label, weather_code, convective_risk })

test('una tormenta de madrugada no bloquea el deporte', () => {
  assert.equal(stormAhead([slot('21:00', 0), slot('03:00', 95), slot('06:00', 96, 'severe'), slot('09:00', 1)]), false)
})

test('una tormenta de día o de noche sí lo bloquea', () => {
  assert.equal(stormAhead([slot('15:00', 95)]), true)
  assert.equal(stormAhead([slot('09:00', null, 'high')]), true)
  assert.equal(stormAhead([slot('00:00', 99)]), true) // de 21 a 24 h
})

test('una tormenta a más de 12 h no bloquea: es lo mismo que mira el puntaje', () => {
  // Son las 14: la franja en curso termina a las 15 y la tormenta es mañana a la tarde.
  const quiet = ['15:00', '18:00', '21:00', '00:00', '03:00', '06:00', '09:00', '12:00'].map(h => slot(h, 0))
  assert.equal(stormAhead([...quiet, slot('15:00', 95), slot('18:00', 95)]), false)
  assert.equal(stormAhead([slot('15:00', 0), slot('18:00', 0), slot('21:00', 0), slot('00:00', 95)]), true)
})

test('de madrugada las 12 h se cuentan desde las 06:00', () => {
  const night = [slot('00:00', 95), slot('03:00', 95), slot('06:00', 95)]
  const day = (stormAt: string) => ['09:00', '12:00', '15:00', '18:00', '21:00'].map(h => slot(h, h === stormAt ? 95 : 0))
  assert.equal(stormAhead([...night, ...day('')], '06:00'), false)
  assert.equal(stormAhead([...night, ...day('18:00')], '06:00'), true)
  assert.equal(stormAhead([...night, ...day('21:00')], '06:00'), false)
})

test('sin franjas no se inventa una tormenta', () => {
  assert.equal(stormAhead(undefined), false)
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
