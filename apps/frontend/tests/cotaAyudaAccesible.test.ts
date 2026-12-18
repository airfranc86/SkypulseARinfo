import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

// E2E audit H2: the "?" next to the snow level explained itself only through a `title` on a <span>: a phone has no
// hover and the keyboard could not reach it. It has to be a real button that opens the text on screen.
const fuente = readFileSync(new URL('../src/components/clima/DayArc.tsx', import.meta.url), 'utf8').replaceAll('\r\n', '\n')
const inicio = fuente.indexOf('aria-label="¿Qué es la cota de nieve?"')
const boton = fuente.slice(fuente.lastIndexOf('<button', inicio), fuente.indexOf('</button>', inicio))

test('the snow level "?" is a <button type="button"> the keyboard can reach', () => {
  assert.ok(inicio > 0, 'no se encontró el "?"')
  assert.match(boton, /^<button\s+type="button"/)
})

test('the "?" toggles the explanation and says whether it is open', () => {
  assert.match(boton, /onClick=\{onToggleHelp\}/)
  assert.match(boton, /aria-expanded=\{helpOpen\}/)
  assert.match(fuente, /helpOpen && \(\s*<p id=\{helpId\}/)
})

test('the explanation text is shown on screen, not only in a tooltip', () => {
  assert.match(fuente, /const SNOW_LEVEL_HELP =\s*'Cota de nieve: altura aproximada[^']*a partir de la cual puede nevar/)
  assert.match(fuente, /\{SNOW_LEVEL_HELP\}/)
})

test('the "?" is at least 24x24 px (WCAG 2.5.8)', () => {
  assert.match(boton, /width: '24px', height: '24px'/)
})
