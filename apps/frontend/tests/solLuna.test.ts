import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dayFraction, daylightHeadline, riseSetText, upSegments } from '../src/lib/solLuna.ts'

test('dayFraction places a time on the day', () => {
  assert.equal(dayFraction('00:00'), 0)
  assert.equal(dayFraction('06:00'), 0.25)
})

test('a body that rises and later sets has one stretch', () => {
  assert.deepEqual(upSegments('06:00', '18:00', true), [[0.25, 0.75]])
})

test('a body that is up from yesterday and rises again tonight has two stretches', () => {
  assert.deepEqual(upSegments('18:00', '06:00', false), [[0, 0.25], [0.75, 1]])
})

test('a day with a single event fills from that event to the edge of the day', () => {
  assert.deepEqual(upSegments('12:00', null, true), [[0.5, 1]])
  assert.deepEqual(upSegments(null, '12:00', false), [[0, 0.5]])
})

test('with no event the whole day follows where the body is now', () => {
  assert.deepEqual(upSegments(null, null, true), [[0, 1]])
  assert.deepEqual(upSegments(null, null, false), [])
})

test('rise and set read in the order they happen', () => {
  assert.equal(riseSetText('05:44', '20:09'), 'Sale 05:44 · Se pone 20:09')
  assert.equal(riseSetText('22:00', '10:40'), 'Se pone 10:40 · Sale 22:00')
})

test('a missing event is said in words', () => {
  assert.equal(riseSetText('13:10', null), 'Sale 13:10 · Hoy no se pone')
  assert.equal(riseSetText(null, '09:00'), 'Se pone 09:00 · Hoy no sale')
  assert.equal(riseSetText(null, null), 'Hoy no sale ni se pone')
})

test('the headline names the Sun when the server only says when it rises', () => {
  assert.equal(daylightHeadline('Sale en 2h 10m'), 'El Sol sale en 2h 10m')
  assert.equal(daylightHeadline('Quedan 4h 30m de luz'), 'Quedan 4h 30m de luz')
  assert.equal(daylightHeadline('Amanece en 8h 02m'), 'Amanece en 8h 02m')
})

const card = readFileSync(new URL('../src/components/clima/DayArc.tsx', import.meta.url), 'utf8')

test('the card is only the Sun and the Moon, each with its times', () => {
  assert.doesNotMatch(card, /snowLevel|[Cc]ota de nieve/)
  assert.match(card, /name="Sol"/)
  assert.match(card, /name="Luna"/)
  assert.match(card, /moonPhase\.moonrise_label/)
  assert.match(card, /moonPhase\.moonset_label/)
})
