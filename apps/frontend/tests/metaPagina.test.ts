import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { TITULOS, canonicaDeRuta, descripcionDeRuta } from '../src/lib/metaPagina.ts'
import { TOOLS } from '../src/lib/toolRegistry.ts'

// U25: descripción y dirección canónica propias en cada ruta. U15: un nombre por herramienta.

const RUTAS = ['/', ...TOOLS.map((tool) => tool.path), '/alertas', '/privacidad', '/datos']
const read = (rel: string) => readFileSync(new URL(rel, import.meta.url), 'utf8')

test('every page has its own description, of a length a search engine shows whole', () => {
  const textos = RUTAS.map(descripcionDeRuta)
  assert.equal(new Set(textos).size, RUTAS.length)
  for (const [i, texto] of textos.entries()) {
    assert.ok(texto.length >= 50 && texto.length <= 160, `${RUTAS[i]}: ${texto.length} caracteres`)
  }
})

test('the canonical address is the route itself, without case, trailing slash or query', () => {
  assert.equal(canonicaDeRuta('/'), 'https://skypulse-ar.vercel.app/')
  assert.equal(canonicaDeRuta('/Tender-Ropa/'), 'https://skypulse-ar.vercel.app/tender-ropa')
})

test('a page that does not exist, or the hidden gallery, has no canonical address', () => {
  assert.equal(canonicaDeRuta('/no-existe'), null)
  assert.equal(canonicaDeRuta('/preguntale'), null)
})

test('the tab of each tool carries the same name as its card on Inicio', () => {
  for (const tool of TOOLS) assert.equal(TITULOS[tool.path], `SkyPulse — ${tool.title}`)
})

test('the card name of each tool starts with its menu name, or contains it', () => {
  for (const { label, title } of TOOLS) assert.ok(title.toLowerCase().includes(label.toLowerCase()), `${label} / ${title}`)
})

test('the page heading is the name of the tool', () => {
  const PAGINAS: Record<string, string> = {
    '/tender-ropa': 'TenderRopa', '/terremotos': 'Terremotos', '/nubes': 'Nubes', '/lluvias': 'Lluvias', '/radar': 'Radar',
    '/desastres': 'Desastres', '/niebla': 'Niebla', '/volcanes': 'Volcanes', '/incendios': 'Incendios',
    '/lavar-auto': 'LavarCoche', '/hacer-deporte': 'HacerDeporte', '/cota-de-nieve': 'CotaDeNieve', '/prevision': 'PrevisionClima',
  }
  for (const [ruta, pagina] of Object.entries(PAGINAS)) {
    const source = read(`../src/pages/${pagina}.tsx`)
    const heading = source.match(/<h1[^>]*>\s*([^<{]+?)\s*</)?.[1] ?? source.match(/<PageHeader[\s\S]*?\btitle="([^"]+)"/)?.[1]
    assert.equal(heading, TOOLS.find((tool) => tool.path === ruta)?.title, ruta)
  }
})
