import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

// FRA-472, B3: on a phone the "Volver al inicio" bubble (bottom right) covered what the sun and moon panel aligns to the
// right. The bubble already hides itself while an element marked `data-scroll-bubble-guard` passes under it.

const SRC = new URL('../src/', import.meta.url)
const leer = (ruta: string) => readFileSync(new URL(ruta, SRC), 'utf8').replaceAll('\r\n', '\n')

test('the sun and moon panel is a guard: the bubble hides while it passes under it', () => {
  assert.match(leer('components/clima/DayArc.tsx'), /<div data-scroll-bubble-guard="">/)
})

test('the bubble looks for guards in the page, so the mark is all a component needs', () => {
  assert.match(leer('components/ui/ScrollToTopBubble.tsx'), /document\.querySelector\('\[data-scroll-bubble-guard\]'\)/)
})
