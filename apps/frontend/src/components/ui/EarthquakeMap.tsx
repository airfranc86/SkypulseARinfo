import { useEffect } from 'react'
import { MapContainer, Marker, useMap } from 'react-leaflet'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import '@maplibre/maplibre-gl-leaflet'
import 'maplibre-gl/dist/maplibre-gl.css'
import type { EarthquakeEvent } from '@/lib/api'
import { magnitudeInfo } from '@/lib/magnitude'
import { QUAKE_TARGET_PX, quakeDotPx, quakeMarkerLabel } from '@/lib/sismoMapa'
import {
  OPENFREEMAP_ATTRIBUTION, OPENFREEMAP_STYLE_URL, SPANISH_NAME_FIELD, addLayerOrDetach, namedLabelLayerIds,
} from '@/lib/mapa/openFreeMap'

interface EarthquakeMapProps {
  events: EarthquakeEvent[]
  selectedId: string | null
  onSelect: (id: string) => void
  center: { lat: number; lon: number }
}

function markerIcon(color: string, selected: boolean): L.DivIcon {
  const dot = quakeDotPx(selected)
  return L.divIcon({
    className: '',
    html: `<span style="display:block;margin:${(QUAKE_TARGET_PX - dot) / 2}px;width:${dot}px;height:${dot}px;border-radius:50%;background:${color};border:2px solid rgba(255,255,255,0.85);box-shadow:0 0 0 2px rgba(0,0,0,0.25)${selected ? `,0 0 10px 4px ${color}99` : ''};"></span>`,
    iconSize: [QUAKE_TARGET_PX, QUAKE_TARGET_PX],
    iconAnchor: [QUAKE_TARGET_PX / 2, QUAKE_TARGET_PX / 2],
  })
}

/** Vector background. Without WebGL it cannot draw: the markers stay on a plain background. */
function BaseMap() {
  const map = useMap()
  useEffect(() => {
    const layer = L.maplibreGL({
      style: OPENFREEMAP_STYLE_URL,
      attributionControl: { customAttribution: OPENFREEMAP_ATTRIBUTION },
    })
    if (!addLayerOrDetach(layer, map)) return
    const gl = layer.getMaplibreMap()
    gl.once('load', () => {
      for (const id of namedLabelLayerIds(gl.getStyle().layers)) gl.setLayoutProperty(id, 'text-field', SPANISH_NAME_FIELD)
    })
    return () => {
      layer.remove()
    }
  }, [map])
  return null
}

/** Centra el mapa en el evento seleccionado sin recrear el MapContainer. */
function FlyToSelected({ event }: { event: EarthquakeEvent | null }) {
  const map = useMap()
  useEffect(() => {
    if (event) map.flyTo([event.lat, event.lon], Math.max(map.getZoom(), 6), { duration: 0.6 })
  }, [event, map])
  return null
}

export function EarthquakeMap({ events, selectedId, onSelect, center }: EarthquakeMapProps) {
  const selectedEvent = events.find(e => e.id === selectedId) ?? null

  return (
    // isolate: Leaflet's panes and controls use z-index 400 to 1000; without their own
    // stacking context they would paint over the sticky header, the location dropdown and the cookie banner.
    <div className="isolate rounded-xl overflow-hidden" style={{ height: 320, border: '1px solid var(--color-border)' }}>
      <MapContainer
        center={[center.lat, center.lon]}
        zoom={5}
        maxZoom={18}
        style={{ height: '100%', width: '100%' }}
        scrollWheelZoom={false}
      >
        <BaseMap />
        <FlyToSelected event={selectedEvent} />
        {events.map(ev => (
          <Marker
            key={ev.id}
            position={[ev.lat, ev.lon]}
            icon={markerIcon(magnitudeInfo(ev.magnitude).dotColor, ev.id === selectedId)}
            title={quakeMarkerLabel(ev)}
            alt={quakeMarkerLabel(ev)}
            eventHandlers={{ click: () => onSelect(ev.id) }}
          />
        ))}
      </MapContainer>
    </div>
  )
}
