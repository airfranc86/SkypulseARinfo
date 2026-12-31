import { test } from 'node:test'
import { readdirSync, readFileSync } from 'node:fs'
import assert from 'node:assert/strict'
import { formatNumber } from '../src/lib/formato.ts'
import { dayText } from '../src/lib/dates.ts'

// U14: un solo formato para números y fechas (coma decimal, punto de miles, "31 dic").

test('decimals use a comma and always show the digits asked for', () => {
  assert.equal(formatNumber(14.52, 1), '14,5')
  assert.equal(formatNumber(6, 1), '6,0')
  assert.equal(formatNumber(0, 1), '0,0')
})

test('thousands use a dot from 1.000 on, not only from 10.000', () => {
  assert.equal(formatNumber(2245.8), '2.246')
  assert.equal(formatNumber(2000), '2.000')
  assert.equal(formatNumber(12_345.6, 1), '12.345,6')
  assert.equal(formatNumber(869), '869')
})

test('a value that rounds to zero has no minus sign', () => {
  assert.equal(formatNumber(-0.02, 1), '0,0')
  assert.equal(formatNumber(-3.4), '-3')
})

test('a day is written as in Previsión: relative name or weekday, plus the short date', () => {
  assert.equal(dayText('2026-12-31', '2026-12-31'), 'Hoy 31 dic')
  assert.equal(dayText('2027-01-01', '2026-12-31'), 'Mañana 1 ene')
  assert.equal(dayText('2027-01-02', '2026-12-31'), 'Sáb 2 ene')
})

test('every clock time is written in 24 hours, including the ones only a screen reader says', () => {
  const src = new URL('../src/', import.meta.url)
  const llamadas = readdirSync(src, { recursive: true, encoding: 'utf8' })
    .filter((ruta) => /\.tsx?$/.test(ruta))
    .flatMap((ruta) =>
      [...readFileSync(new URL(ruta.replaceAll('\\', '/'), src), 'utf8').matchAll(/toLocaleTimeString\([^)]*\)/g)].map((m) => ({ ruta, texto: m[0] })),
    )

  assert.ok(llamadas.length >= 4, `se esperaban al menos 4 horas, hay ${llamadas.length}`)
  assert.deepEqual(llamadas.filter(({ texto }) => !/hour12:\s*false/.test(texto)), [])
})
