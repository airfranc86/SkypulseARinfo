import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const app = readFileSync(new URL('../src/App.tsx', import.meta.url), 'utf8')

test('App does not render a pressure map with hardcoded weather data', () => {
  assert.doesNotMatch(app, /PressureIsobarMap|value_hpa\s*:|fronts=\{\[/)
})

test('App does not render the unfinished SIGMET card', () => {
  assert.doesNotMatch(app, /SigmetCard|VITE_SIGMET_VISIBLE/)
})
