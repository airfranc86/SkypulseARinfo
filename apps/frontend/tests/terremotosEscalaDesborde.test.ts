import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

// E2E audit H1: the active-magnitude marker was a full-width box moved with translateX(<n>%). At M7+ that box ended a whole
// bar-width past the bar, so /terremotos scrolled sideways on desktop (1469 px in a 1280 px window). The marker has to be
// placed with `left` on a zero-width box, so it never extends past the bar.
const fuente = readFileSync(new URL('../src/components/ui/MagnitudeScaleBar.tsx', import.meta.url), 'utf8').replaceAll('\r\n', '\n')
const marcador = fuente.slice(fuente.indexOf('activeIdx >= 0 && ('), fuente.indexOf('Tick marks'))

test('the active marker is placed with `left`, on a zero-width box', () => {
  assert.match(marcador, /left: `\$\{\(activeIdx \/ \(n - 1\)\) \* 100\}%`/)
  assert.match(marcador, /width: 0/)
})

test('the marker box is not a 100%-wide box moved with translateX', () => {
  assert.doesNotMatch(marcador, /width: '100%'/)
  assert.doesNotMatch(marcador, /translateX\(\$\{/)
})

test('the marker still slides instead of jumping (transition on left)', () => {
  assert.match(marcador, /transition:left_0\.6s/)
})
