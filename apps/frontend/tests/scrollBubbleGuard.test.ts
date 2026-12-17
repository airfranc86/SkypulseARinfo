import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

// FRA-472, B3: on a phone the "Volver al inicio" bubble (bottom right) covered the "?" of the snow level in the sun and
// moon panel. The bubble already hides itself while an element marked `data-scroll-bubble-guard` passes under it.

const SRC = new URL('../src/', import.meta.url)
const leer = (ruta: string) => readFileSync(new URL(ruta, SRC), 'utf8').replaceAll('\r\n', '\n')

test('the "?" of the snow level is a guard: the bubble hides while it passes under it', () => {
  const dayArc = leer('components/clima/DayArc.tsx')
  const ayuda = dayArc.slice(dayArc.indexOf('aria-label="¿Qué es la cota de nieve?"') - 400, dayArc.indexOf('aria-label="¿Qué es la cota de nieve?"') + 200)
  assert.match(ayuda, /data-scroll-bubble-guard=""/)
})

test('the bubble looks for guards in the page, so the mark is all a component needs', () => {
  assert.match(leer('components/ui/ScrollToTopBubble.tsx'), /document\.querySelector\('\[data-scroll-bubble-guard\]'\)/)
})
