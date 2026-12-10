import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import {
  OPENFREEMAP_ATTRIBUTION, OPENFREEMAP_STYLE_URL, SPANISH_NAME_FIELD, addLayerOrDetach, namedLabelLayerIds,
} from '../src/lib/mapa/openFreeMap.ts'

// FRA-325: the earthquake map draws OpenFreeMap, which allows commercial use without a key, instead
// of Esri's raw tiles, whose licence did not clearly cover this site.

const read = (path: string) => readFileSync(new URL(path, import.meta.url), 'utf8')

test('the base map is the dark OpenFreeMap style', () => {
  assert.equal(OPENFREEMAP_STYLE_URL, 'https://tiles.openfreemap.org/styles/dark')
})

test('the attribution names OpenFreeMap, OpenMapTiles and OpenStreetMap with links', () => {
  for (const credit of ['OpenFreeMap', 'OpenMapTiles', 'OpenStreetMap']) {
    assert.match(OPENFREEMAP_ATTRIBUTION, new RegExp(`<a href="https://[^"]+"[^>]*>[^<]*${credit}`))
  }
})

test('the CSP lets the browser fetch the style, tiles, fonts and sprites', () => {
  assert.match(read('../vercel.json'), /connect-src [^;]*https:\/\/tiles\.openfreemap\.org[ ;]/)
})

test('the earthquake map uses that style and attribution', () => {
  const source = read('../src/components/ui/EarthquakeMap.tsx')
  assert.match(source, /style: OPENFREEMAP_STYLE_URL/)
  assert.match(source, /customAttribution: OPENFREEMAP_ATTRIBUTION/)
})

test('nothing asks Esri for tiles any more', () => {
  const src = new URL('../src/', import.meta.url)
  const files = (readdirSync(src, { recursive: true }) as string[]).filter((f) => /\.(ts|tsx)$/.test(f))
  for (const file of files) {
    assert.doesNotMatch(readFileSync(new URL(file.replaceAll('\\', '/'), src), 'utf8'), /arcgisonline/, file)
  }
  assert.doesNotMatch(read('../vercel.json'), /arcgisonline/)
})

// The style labels places in English ("Falkland Islands"); this site is Argentine and in Spanish.

test('labels take the Spanish name first, then the Latin one, then the local one', () => {
  assert.deepEqual(SPANISH_NAME_FIELD, ['coalesce', ['get', 'name:es'], ['get', 'name:latin'], ['get', 'name']])
})

test('only the labels that write a name are renamed, not road numbers or shapes', () => {
  const layers = [
    { id: 'place', type: 'symbol', layout: { 'text-field': ['coalesce', ['get', 'name_en'], ['get', 'name']] } },
    { id: 'water', type: 'symbol', layout: { 'text-field': '{name:latin}' } },
    { id: 'shield', type: 'symbol', layout: { 'text-field': ['to-string', ['get', 'ref']] } },
    { id: 'icon-only', type: 'symbol', layout: {} },
    { id: 'roads', type: 'line' },
  ]
  assert.deepEqual(namedLabelLayerIds(layers), ['place', 'water'])
})

test('the earthquake map renames them once the style has loaded', () => {
  const source = read('../src/components/ui/EarthquakeMap.tsx')
  assert.match(source, /namedLabelLayerIds\(/)
  assert.match(source, /setLayoutProperty\(id, 'text-field', SPANISH_NAME_FIELD\)/)
})

// Without WebGL the MapLibre layer throws while Leaflet is adding it, after Leaflet has already
// registered it and bound its move and zoom handlers. It has to leave the map completely.

/** Mimics Leaflet's order: register the layer, then call its `onAdd`; removing calls `onRemove`. */
function fakeLayer(onAddFails: boolean) {
  const registered = new Set<unknown>()
  const layer = {
    onRemove: (): unknown => {
      if (onAddFails) throw new TypeError('no GL map to tear down')
      return layer
    },
    addTo() {
      registered.add(layer)
      if (onAddFails) throw new Error('Failed to initialize WebGL')
      return layer
    },
    remove() {
      layer.onRemove()
      registered.delete(layer)
      return layer
    },
  }
  return { layer, registered }
}

test('a layer that cannot start is taken off the map without throwing', () => {
  const { layer, registered } = fakeLayer(true)
  const warn = console.warn
  console.warn = () => {}
  try {
    assert.equal(addLayerOrDetach(layer, {}), false)
  } finally {
    console.warn = warn
  }
  assert.equal(registered.size, 0)
})

test('a layer that starts stays on the map', () => {
  const { layer, registered } = fakeLayer(false)
  assert.equal(addLayerOrDetach(layer, {}), true)
  assert.equal(registered.size, 1)
})
