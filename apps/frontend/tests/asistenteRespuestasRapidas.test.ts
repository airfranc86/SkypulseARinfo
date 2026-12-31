import { test } from 'node:test'
import assert from 'node:assert/strict'
import { respuestasRapidas } from '../src/lib/asistente/respuestasRapidas.ts'

// The "quick answers" shown when the model cannot answer: computed in the browser, with what the app already loaded and
// with the same rules the pages use (buildVerdict's lines, the best-day floor of the laundry tool). Nothing is requested.

const HOY = '2026-10-08'
const dia = (sobre: object) => ({ date: '2026-10-10', label: 'Excelente', score: 92, is_best: true, ...sobre }) as never

test('with no data there are no quick answers', () => {
  assert.deepEqual(respuestasRapidas({ veredicto: null, diasRopa: null, hoy: HOY }), [])
  assert.deepEqual(respuestasRapidas({ veredicto: [], diasRopa: [], hoy: HOY }), [])
})

test('the day answer is the first two lines of the verdict the forecast page shows', () => {
  const r = respuestasRapidas({
    veredicto: [{ text: 'Sin lluvia prevista en las próximas 24 h' }, { text: 'Mañana, lluvia desde las 15' }, { text: 'tercera' }],
    diasRopa: null, hoy: HOY,
  })
  assert.deepEqual(r, [
    { id: 'dia', pregunta: '¿Cómo viene el día?', texto: 'Sin lluvia prevista en las próximas 24 h. Mañana, lluvia desde las 15.' },
  ])
})

test('verdict lines are not doubled up with punctuation and blank lines are skipped', () => {
  const r = respuestasRapidas({ veredicto: [{ text: '  ' }, { text: 'Tormenta probable.' }], diasRopa: null, hoy: HOY })
  assert.equal(r[0].texto, 'Tormenta probable.')
})

test('the laundry answer names the best day, only when it qualifies (Excelente or Bueno)', () => {
  const buena = respuestasRapidas({ veredicto: null, diasRopa: [dia({})], hoy: HOY })
  assert.deepEqual(buena, [
    { id: 'ropa', pregunta: '¿Cuándo conviene tender la ropa?', texto: 'El mejor día para tender la ropa es el sáb 10 oct.' },
  ])
  const manana = respuestasRapidas({ veredicto: null, diasRopa: [dia({})], hoy: '2026-10-09' })
  assert.equal(manana[0].texto, 'El mejor día para tender la ropa es mañana, 10 oct.')
  assert.deepEqual(respuestasRapidas({ veredicto: null, diasRopa: [dia({ label: 'Regular', score: 50 })], hoy: HOY }), [])
  assert.deepEqual(respuestasRapidas({ veredicto: null, diasRopa: [dia({ is_best: false })], hoy: HOY }), [])
})

test('both answers come in a fixed order: day first, laundry second', () => {
  const r = respuestasRapidas({ veredicto: [{ text: 'Sin lluvia.' }], diasRopa: [dia({})], hoy: HOY })
  assert.deepEqual(r.map((x) => x.id), ['dia', 'ropa'])
})

test('no quick answer names the model, a provider or an official warning', () => {
  const r = respuestasRapidas({ veredicto: [{ text: 'Sin lluvia.' }], diasRopa: [dia({})], hoy: HOY })
  assert.doesNotMatch(JSON.stringify(r), /groq|openai|llama|inteligencia artificial|aviso oficial/i)
})
