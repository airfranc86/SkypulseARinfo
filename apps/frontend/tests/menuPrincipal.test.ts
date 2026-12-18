import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const read = (path: string) => readFileSync(new URL(path, import.meta.url), 'utf8').replace(/\r\n/g, '\n')

const app = read('../src/App.tsx')
const menu = read('../src/components/ui/MenuPrincipal.tsx')

// The header menu is one button that opens a still panel. The two animated pill rows (InfiniteNavRail)
// no longer sit in the header: nothing in the menu moves on its own.

test('el header monta el menú agrupado y ya no las dos filas animadas', () => {
  assert.equal((app.match(/<MenuPrincipal\b/g) ?? []).length, 1)
  assert.ok(!app.includes('<InfiniteNavRail'), 'App.tsx still mounts the animated pill rows')
  assert.ok(!app.includes('NAV_CATALOG'), 'App.tsx still builds the old pill rows')
})

test('el menú sale del registro: un grupo por familia, sin nombrar herramientas a mano', () => {
  assert.match(menu, /TOOL_FAMILIES\.map\(/)
  assert.ok(!/path="\//.test(menu) && !/to="\//.test(menu), 'the menu must not hardcode routes')
})

test('el botón dice si el panel está abierto y el panel se cierra con Escape', () => {
  assert.match(menu, /aria-expanded=\{open\}/)
  assert.match(menu, /aria-controls=\{PANEL_ID\}/)
  assert.match(menu, /'Escape'/)
})

test('el panel se cierra al elegir un destino o al tocar fuera', () => {
  assert.match(menu, /onPick=\{\(\) => setOpen\(false\)\}/)
  assert.match(menu, /onClick=\{onPick\}/)
  assert.match(menu, /pointerdown/)
})

test('el menú no se mueve solo: sin requestAnimationFrame ni animaciones infinitas', () => {
  assert.ok(!/requestAnimationFrame|infinite/.test(menu))
})

test('el panel entra con un solo movimiento corto, y solo si la persona no pidió reducir movimiento', () => {
  assert.match(menu, /motion-safe:animate-\[menuDrop_180ms_/)
  assert.match(read('../src/index.css'), /@keyframes menuDrop \{/)
})

test('el panel declara su elevación una sola vez: borde, sin sombra encima', () => {
  const nav = menu.slice(menu.indexOf('<nav'), menu.indexOf('>', menu.indexOf('<nav')))
  assert.match(nav, /border-b/)
  assert.ok(!/shadow-/.test(nav))
})

test('la alerta de volcán sigue marcando su enlace en el menú', () => {
  assert.match(app, /'\/volcanes'/)
  assert.match(menu, /badges\[path\]/)
})
