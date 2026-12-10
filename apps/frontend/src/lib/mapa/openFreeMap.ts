/**
 * Base map of the earthquake map: OpenFreeMap (https://openfreemap.org), vector tiles of OpenStreetMap data. Free,
 * commercial use allowed, no key and no request limit; it asks for the attribution below. Its origin is listed in
 * `connect-src` (vercel.json). FRA-325.
 */
export const OPENFREEMAP_STYLE_URL = 'https://tiles.openfreemap.org/styles/dark'

const link = (href: string, text: string) => `<a href="${href}" target="_blank" rel="noopener noreferrer">${text}</a>`

export const OPENFREEMAP_ATTRIBUTION = [
  link('https://openfreemap.org', 'OpenFreeMap'),
  `&copy; ${link('https://www.openmaptiles.org/', 'OpenMapTiles')}`,
  `Datos de ${link('https://www.openstreetmap.org/copyright', 'OpenStreetMap')}`,
].join(' ')

/** The style labels places in English ("Falkland Islands"); the tiles also carry the Spanish name ("Islas Malvinas"). */
export const SPANISH_NAME_FIELD = ['coalesce', ['get', 'name:es'], ['get', 'name:latin'], ['get', 'name']]

interface StyleLayer {
  id: string
  type: string
  layout?: object
}

/** Ids of the label layers that write a place name (road numbers and icons are left alone). */
export function namedLabelLayerIds(layers: readonly StyleLayer[]): string[] {
  return layers
    .filter((layer) => {
      const field = (layer.layout as { 'text-field'?: unknown } | undefined)?.['text-field']
      return layer.type === 'symbol' && JSON.stringify(field ?? '').includes('name')
    })
    .map((layer) => layer.id)
}

interface DetachableLayer<TMap> {
  addTo(map: TMap): unknown
  remove(): unknown
  onRemove?: unknown
}

/**
 * Adds the layer, or takes it off completely if it cannot start (no WebGL). Leaflet registers a layer and binds its
 * map events before calling `onAdd`, so a failed one has to be removed; its own `onRemove` would throw, having nothing
 * to tear down.
 */
export function addLayerOrDetach<TMap>(layer: DetachableLayer<TMap>, map: TMap): boolean {
  try {
    layer.addTo(map)
    return true
  } catch (error) {
    console.warn('Earthquake base map unavailable', error)
    layer.onRemove = () => layer
    layer.remove()
    return false
  }
}
