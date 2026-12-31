import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { DECISION_SHORTCUTS } from '../src/lib/landingNow.ts'
import { LANDING_FAMILIES } from '../src/lib/landingCatalog.ts'
import { TOOLS } from '../src/lib/toolRegistry.ts'
import { copyDe } from '../src/lib/alertas/copy.ts'

const read = (rel: string) => readFileSync(new URL(rel, import.meta.url), 'utf8')

test('Inicio shows each tool once: the shortcuts are not repeated in the catalog', () => {
  const enAtajos = DECISION_SHORTCUTS.map((s) => s.to)
  const enCatalogo = LANDING_FAMILIES.flatMap((group) => group.tools.map((tool) => tool.path))
  assert.deepEqual(enCatalogo.filter((path) => enAtajos.includes(path)), [])
  assert.deepEqual([...enAtajos, ...enCatalogo].sort(), TOOLS.map((tool) => tool.path).sort())
})

test('Avisos opens with one short sentence that says it is not an official alert', () => {
  for (const copy of [copyDe(true, true), copyDe(true, false), copyDe(false, false)]) {
    assert.ok(copy.resumen.length <= 130, copy.resumen)
    assert.match(copy.resumen, /tu ciudad/)
  }
  assert.match(copyDe(true, true).resumen, /oficial/)
  assert.match(copyDe(false, false).resumen, /todavía no/)
})

test('Avisos puts the form before the schedule and the details', () => {
  const page = read('../src/pages/Alertas.tsx')
  const at = (needle: string) => {
    const i = page.indexOf(needle)
    assert.ok(i > 0, needle)
    return i
  }
  assert.ok(at('{COPY.resumen}') < at('<ControlesAvisos'))
  assert.ok(at('<ControlesAvisos') < at('{COPY.intro}'))
  assert.ok(at('{COPY.intro}') < at('href={SMN_URL}'))
})
