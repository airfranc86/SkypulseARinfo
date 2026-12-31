import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'

// /preguntale is the mascot review gallery. It exists only on the dev server (`vite`) and only with
// VITE_ASISTENTE_VISIBLE === 'true': in a production build it behaves like a route that does not exist (owner decision of
// 2026-12-17, after the iPhone test; before that, owner decision D8 kept it public behind the flag). No menu link, outside
// the tool registry, and nothing of Mora in the main chunk.

const SRC = new URL('../src/', import.meta.url)

function leer(ruta: string): string {
  return readFileSync(new URL(ruta, SRC), 'utf8').replaceAll('\r\n', '\n')
}

function archivos(dir: string): string[] {
  const salida: string[] = []
  for (const nombre of readdirSync(dir)) {
    const ruta = join(dir, nombre)
    if (statSync(ruta).isDirectory()) salida.push(...archivos(ruta))
    else if (/\.(ts|tsx)$/.test(nombre)) salida.push(ruta)
  }
  return salida
}

const APP = leer('App.tsx')

test('App reads the flag once from the build env with the existing config reader', () => {
  assert.match(APP, /leerConfigAsistente\(import\.meta\.env\)/)
})

test('the /preguntale route exists only on the dev server and only behind the flag', () => {
  assert.match(
    APP,
    /const GALERIA_DE_MORA\s*=\s*CONFIG_ASISTENTE\.visible\s*&&\s*import\.meta\.env\.DEV\b/,
    'the gallery needs the flag AND the dev server',
  )
  const rutas = [...APP.matchAll(/<Route\s+path="\/preguntale"/g)]
  assert.equal(rutas.length, 1, 'exactly one /preguntale route')
  const antes = APP.slice(0, rutas[0].index).split('\n').slice(-2).join('\n')
  assert.match(antes, /GALERIA_DE_MORA\s*&&\s*Preguntale\s*&&/, 'the route must be guarded by GALERIA_DE_MORA and the page')
})

test('the page loads lazily only on the dev server (so a production build ships no chunk of it) and nothing of Mora is imported statically', () => {
  assert.match(APP, /const Preguntale = import\.meta\.env\.DEV\s*\?\s*lazy\(\(\) => import\('@\/pages\/Preguntale'\)/)
  assert.doesNotMatch(APP, /^import .*components\/asistente/m, 'Mascota must not be a static import of App.tsx')
  assert.doesNotMatch(APP, /^import .*pages\/Preguntale/m)
})

test('the tab title is set for /preguntale', () => {
  assert.match(leer('lib/metaPagina.ts'), /'\/preguntale':\s*'SkyPulse — Preguntale a Mora'/)
})

test('usePageTitle delegates to the pure rule and passes it the gallery switch (the rule itself is covered in tituloPagina.test.ts)', () => {
  const hook = leer('hooks/usePageTitle.ts')
  assert.match(hook, /GALERIA_VISIBLE\s*=\s*leerConfigAsistente\(import\.meta\.env\)\.visible\s*&&\s*import\.meta\.env\.DEV\b/)
  assert.match(hook, /RUTAS_CON_BANDERA\s*=\s*new Set\(\['\/preguntale'\]\)/)
  assert.match(hook, /tituloDeRuta\(\s*location\.pathname,\s*TITULOS,\s*NOT_FOUND_TITLE,\s*RUTAS_CON_BANDERA,\s*GALERIA_VISIBLE\s*\)/)
})

test('the review page buttons cannot be left mute: disabled with reduced motion or while a blink plays', () => {
  const pagina = leer('pages/Preguntale.tsx')
  assert.match(pagina, /useReducedMotion/)
  assert.match(pagina, /const bloqueado\s*=\s*movimientoReducido\s*\|\|\s*parpadeo\s*!==\s*0/)
  assert.equal((pagina.match(/disabled=\{bloqueado\}/g) ?? []).length, 2, 'both test buttons use the lock')
})

test('only the blink animation closes the blink cycle (a future animation inside .mora must not)', () => {
  assert.match(leer('components/asistente/Mascota.tsx'), /animationName\s*===\s*'mora-parpadeo'/)
})

test('/preguntale has no link anywhere: it is reached by typing the address', () => {
  const conMencion = archivos(fileURLToPath(SRC))
    .filter((f) => readFileSync(f, 'utf8').includes('/preguntale'))
    .map((f) => f.replaceAll('\\', '/').split('/src/')[1])
    .sort()
  assert.deepEqual(conMencion, ['App.tsx', 'hooks/usePageTitle.ts', 'lib/metaPagina.ts'])
})

test('the review page shows the nine moods from the shared list and the four sizes', () => {
  const pagina = leer('pages/Preguntale.tsx')
  assert.match(pagina, /HUMORES/)
  assert.match(pagina, /\[24,\s*44,\s*64,\s*96\]/)
  assert.match(pagina, /Parpadear/)
})
