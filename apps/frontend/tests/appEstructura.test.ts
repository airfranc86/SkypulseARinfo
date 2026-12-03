import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const app = readFileSync(new URL('../src/App.tsx', import.meta.url), 'utf8').replaceAll('\r\n', '\n')

test('App.tsx keeps no module-level mutable state to reach the query cache', () => {
  assert.doesNotMatch(app, /dispatchRef/)
  assert.doesNotMatch(app, /^const queryClient\b/m)
  assert.match(app, /useState\(\(\) => createQueryClient\(dispatch\)\)/)
})

test('RootLayout stays short enough to read at once', () => {
  const start = app.indexOf('function RootLayout')
  assert.notEqual(start, -1)
  const body = app.slice(start, app.indexOf('\n}\n', start))
  assert.ok(body.split('\n').length <= 50, `RootLayout has ${body.split('\n').length} lines`)
})
