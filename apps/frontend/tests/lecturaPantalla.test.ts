import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { contrastRatio } from '../src/lib/navContrast.ts'

// Paso 3 de la auditoría UX (AUDITORIA-UX.md): letra (U11), contraste (U16), títulos (U19), jerga (U22, U23) y botones (U18, U20).

const SRC = new URL('../src/', import.meta.url)
const FILES = (readdirSync(SRC, { recursive: true }) as string[])
  .filter((file) => /\.(tsx?|css)$/.test(file))
  // La galería de Mora solo existe en el servidor de desarrollo.
  .filter((file) => !file.endsWith('Preguntale.tsx'))
const read = (file: string) => readFileSync(new URL(file, SRC), 'utf8')

const MIN_PX = 12

/** Every fixed font size of a source, in px. `em` is relative to a bigger text and is measured in the browser. */
function fontSizes(source: string): { text: string; px: number }[] {
  const PATTERNS = [
    /text-\[(\d*\.?\d+)(rem|px)\]/g,
    /fontSize:\s*['"`](\d*\.?\d+)(rem|px)['"`]/g,
    /fontSize:\s*(\d+)()\b/g,
    /font-size:\s*(\d*\.?\d+)(rem|px)/g,
    /--[\w-]*caption[\w-]*:\s*(\d*\.?\d+)(rem|px)/g,
    /(?:fontSize|font-size):\s*['"`]?clamp\((\d*\.?\d+)(rem|px)/g,
  ]
  return PATTERNS.flatMap((re) =>
    [...source.matchAll(re)].map((m) => ({ text: m[0], px: Number(m[1]) * (m[2] === 'rem' ? 16 : 1) })),
  )
}

test('no text of the app is smaller than 12 px', () => {
  const small = FILES.flatMap((file) =>
    fontSizes(read(file)).filter(({ px }) => px < MIN_PX).map(({ text, px }) => `${file}: ${text} (${px} px)`),
  )
  assert.deepEqual(small, [])
})

/** `hex` at `alpha` over an opaque background, as the browser paints the tinted chips. */
function tint(hex: string, alpha: number, background: string): string {
  const channel = (color: string, i: number) => parseInt(color.slice(1 + i * 2, 3 + i * 2), 16)
  return `#${[0, 1, 2]
    .map((i) => Math.round(channel(hex, i) * alpha + channel(background, i) * (1 - alpha)).toString(16).padStart(2, '0'))
    .join('')}`
}

const CARD = '#0d1e38'

test('the warning red reads on the card, even inside a chip tinted with the same red', () => {
  const warn = read('index.css').match(/--color-warn:\s*(#[0-9a-f]{6})/)?.[1]
  assert.ok(warn)
  assert.ok(contrastRatio(warn, tint(warn, 0.12, CARD)) >= 4.5, `${warn}: ${contrastRatio(warn, tint(warn, 0.12, CARD))}`)
})

test('the old red (4,4:1 on the card) is never a text color', () => {
  const used = FILES.flatMap((file) =>
    [...read(file).matchAll(/(?<![\w-])(?:color|textColor):\s*(?:[^,;}\n]*\?\s*)?'#e05545'/g)].map((m) => `${file}: ${m[0]}`),
  )
  assert.deepEqual(used, [])
})

test('each volcano is a second-level heading, right under the page title', () => {
  const source = read('pages/Volcanes.tsx')
  assert.ok(!/<h3/.test(source))
  assert.match(source, /<h2/)
})

test('no page explains itself with server words or English left in the middle of a sentence', () => {
  for (const file of FILES.filter((name) => name.endsWith('.tsx'))) {
    // Solo lo que se ve: sin comentarios.
    const visible = read(file).replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '')
    assert.ok(!/cach[ée]\s*\d/i.test(visible), `${file}: "Caché N h"`)
    assert.ok(!/supercooled/i.test(visible), `${file}: "supercooled"`)
    assert.ok(!/Riesgo #/i.test(visible), `${file}: "Riesgo #N"`)
    assert.ok(!/que buscas\b/.test(visible), `${file}: "buscas" (voseo: "buscás")`)
  }
})

test('the snow-line help button keeps its 24 px when the row is tight', () => {
  const button = read('components/clima/DayArc.tsx').match(/aria-label="¿Qué es la cota de nieve\?"[\s\S]*?style=/)?.[0] ?? ''
  assert.match(button, /shrink-0/)
})

test('the search hint is one short word, so it is not cut on a 320 px phone', () => {
  assert.match(read('App.tsx'), /<LocationPicker\s+label="Ciudad"/)
})
