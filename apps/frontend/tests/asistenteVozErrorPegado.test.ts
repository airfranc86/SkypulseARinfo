import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

// E2E audit H3: after "No tengo permiso para usar el micrófono…" the red line stayed under the field even after the
// person typed a question and got an answer: the error was only reset when a new listening session started. Sending a
// question calls `cancelar()` (PanelAsistente), so `cancelar` has to drop the stale error too, also when no session runs.
const hook = readFileSync(new URL('../src/hooks/useDictado.ts', import.meta.url), 'utf8').replaceAll('\r\n', '\n')
const cancelar = hook.slice(hook.indexOf('const cancelar = useCallback'), hook.indexOf('const alternar'))

test('cancelar drops the last dictation error', () => {
  assert.match(cancelar, /dictado\?\.abortar\(\)/)
  assert.match(cancelar, /setError\(null\)/)
})

test('the panel calls cancelar when a question is sent', () => {
  const panel = readFileSync(new URL('../src/components/asistente/PanelAsistente.tsx', import.meta.url), 'utf8').replaceAll('\r\n', '\n')
  const alEnviar = panel.slice(panel.indexOf('const alEnviar'), panel.indexOf('const alEntender'))
  assert.match(alEnviar, /voz\.cancelar\(\)/)
})
