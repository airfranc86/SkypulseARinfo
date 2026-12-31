import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { southWest } from '../src/lib/coordenadas.ts'
import { SECCIONES_PRIVACIDAD } from '../src/lib/privacidad.ts'
import { toolByPath } from '../src/lib/toolRegistry.ts'

// Textos de AUDITORIA-UX.md: U07, U08, U09, U10, U21 y U24.

const read = (path: string) => readFileSync(new URL(path, import.meta.url), 'utf8')
const desastres = read('../src/pages/Desastres.tsx')
const radar = read('../src/pages/Radar.tsx')

test('U10: las coordenadas llevan el hemisferio en letras, sin signo menos y con coma', () => {
  assert.equal(southWest(-37.86, -71.18), '37,86° S · 71,18° O')
  assert.match(read('../src/pages/Volcanes.tsx'), /southWest\(volcan\.lat, volcan\.lon\)/)
})

test('U07: Desastres no repite las afirmaciones que no cierran', () => {
  assert.doesNotMatch(desastres, /megatones|menos de una hora|romper el parabrisas/)
  const erupcion = desastres.slice(desastres.indexOf("id: 'erupcion-volcanica'"), desastres.indexOf('const SECTIONS'))
  assert.doesNotMatch(erupcion, /INPRES/)
  assert.match(erupcion, /oavv\.segemar\.gob\.ar/)
  assert.doesNotMatch(read('../src/data/clouds.ts'), /guardá el paraguas/)
})

test('U08: Radar ofrece un radar real antes de la guía, y la tarjeta dice que es una guía', () => {
  assert.ok(radar.includes('href={SMN_RADAR_URL}'))
  assert.ok(radar.indexOf('href={SMN_RADAR_URL}') < radar.indexOf('¿Qué mide cada uno?'))
  assert.match(read('../src/lib/siteLinks.ts'), /SMN_RADAR_URL = 'https:\/\/www\.smn\.gob\.ar\/radar'/)
  assert.equal(toolByPath('/radar')?.title, 'Cómo leer el radar')
  assert.equal(toolByPath('/radar')?.label, 'Radar')
})

test('U09: la guía infrarroja explica la versión en grises y la de color, que es la del ejemplo', () => {
  assert.match(radar, /en grises/i)
  assert.match(radar, /en color/i)
})

test('U21: la cantidad de fenómenos de la tarjeta es la que tiene la página', () => {
  const total = [...desastres.matchAll(/^ {4}id: '/gm)].length
  assert.match(toolByPath('/desastres')?.description ?? '', new RegExp(`^${total} fenómenos`))
})

test('U24: Privacidad nombra todas las fuentes y dice cuándo se pide la ubicación', () => {
  const texto = SECCIONES_PRIVACIDAD.flatMap((s) => s.parrafos).join('\n')
  for (const fuente of ['SMN', 'USGS', 'EMSC', 'Open-Meteo', 'Aviation Weather Center (NOAA)', 'CheckWX', 'OAVV-SEGEMAR']) {
    assert.ok(texto.includes(fuente), fuente)
  }
  assert.match(texto, /solo cuando tocás «Usar mi ubicación»/)
  assert.doesNotMatch(texto, /vuelve a pedirte el permiso de ubicación/)
})
