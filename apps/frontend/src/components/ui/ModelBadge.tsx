import { useState, useRef, useEffect, useLayoutEffect, useId } from 'react'
import { createPortal } from 'react-dom'
import { Info } from 'lucide-react'

export type ModelKey = 'smn' | 'gfs' | 'usgs' | 'emsc' | 'ecmwf' | 'openmeteo_forecast' | 'smn_openmeteo' | 'segemar' | 'consensus'
type Variant = 'pill' | 'inline' | 'header'

interface ModelMeta {
  label: string
  org: string
  color: string
  description: string
  reliability?: string
  updateFreq?: string
}

const MODELS: Record<ModelKey, ModelMeta> = {
  smn: {
    label: 'SMN',
    org: 'Argentina',
    color: '#3ecf7a',
    description: 'Observación real desde estaciones meteorológicas del SMN.',
    reliability: 'Precisión alta (dato medido, no pronóstico)',
    updateFreq: 'Cada 1h',
  },
  gfs: {
    label: 'GFS',
    org: 'NOAA',
    color: '#c8a84b',
    description: 'Modelo numérico global de NOAA.',
    reliability: '~85% a 3 días · ~70% a 7 días',
    updateFreq: '4 veces al día',
  },
  ecmwf: {
    label: 'ECMWF',
    org: 'Europa',
    color: '#c8a84b',
    description: 'Modelo europeo de pronóstico (ECMWF IFS), vía Open-Meteo.',
    reliability: '~90% a 3 días',
    updateFreq: '2 veces al día',
  },
  usgs: {
    label: 'USGS',
    org: 'EE.UU.',
    color: '#f06b5a',
    description: 'Red sísmica global del U.S. Geological Survey.',
    reliability: 'Tiempo real',
    updateFreq: 'Continua',
  },
  emsc: {
    label: 'EMSC',
    org: 'Europa',
    color: '#f06b5a',
    description: 'Centro Sismológico Europeo · incluye red NSNA/INPRES de Argentina con menor latencia.',
    reliability: 'Tiempo real · datos INPRES',
    updateFreq: 'Continua',
  },
  // El pronóstico (Previsión, herramientas e Incendios) sale de Open-Meteo.
  openmeteo_forecast: {
    label: 'Open-Meteo',
    org: 'Modelos',
    color: '#c8a84b',
    description: 'Observación y pronóstico de Open-Meteo, que combina modelos numéricos globales como GFS (NOAA) y ECMWF (Europa).',
    reliability: '~85% a 3 días',
    updateFreq: 'Cada hora',
  },
  smn_openmeteo: {
    label: 'SMN + Open-Meteo',
    org: 'Mixto',
    color: '#c8a84b',
    description: 'Esta página combina observación en tiempo real (SMN) y pronóstico de Open-Meteo, que usa modelos numéricos como GFS (NOAA) y ECMWF (Europa).',
    reliability: 'Actual: alta (SMN) · Pronóstico: ~85% a 3d',
    updateFreq: 'SMN: 1h · Open-Meteo: cada hora',
  },
  segemar: {
    label: 'OAVV',
    org: 'SEGEMAR',
    color: '#f06b5a',
    description: 'Observatorio Argentino de Vigilancia Volcánica del Servicio Geológico Minero Argentino.',
    reliability: 'Fuente oficial Argentina',
    updateFreq: 'Cada 2 horas',
  },
  consensus: {
    label: 'Consenso modelos',
    org: 'GFS + ECMWF',
    color: '#c8a84b',
    description: 'La temperatura es el promedio de GFS (NOAA) y ECMWF (Europa); la lluvia, el viento y el ícono siguen a ECMWF, el modelo con mejor desempeño sobre Argentina según la verificación del propio ECMWF.',
    updateFreq: 'GFS: 4x/día · ECMWF: 2x/día',
  },
}

interface Props {
  model: ModelKey
  variant?: Variant
}

/**
 * Badge informativo que indica el modelo meteorológico de una sección.
 * Variantes:
 * - `header`: pill al lado del subtitle en PageHeader (con ícono info)
 * - `inline`: badge pequeño en esquina de card (requiere position:relative en el padre)
 */
export function ModelBadge({ model, variant = 'inline' }: Props) {
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  const buttonRef = useRef<HTMLButtonElement>(null)
  const popoverRef = useRef<HTMLDivElement>(null)
  const popoverId = useId()
  const meta = MODELS[model]

  useEffect(() => {
    if (!open) return
    const onClickOutside = (e: MouseEvent) => {
      // El popover vive en un portal (fuera del wrapper del botón): un clic adentro no es "afuera".
      const target = e.target as Node
      const inside = ref.current?.contains(target) || popoverRef.current?.contains(target)
      if (!inside) setOpen(false)
    }
    const onEscape = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      setOpen(false)
      buttonRef.current?.focus()
    }
    // Con el popover en position:fixed (para poder salir del recorte de tarjetas
    // con overflow-x:auto), el scroll lo dejaría "flotando" desconectado del botón.
    const onScroll = () => setOpen(false)
    document.addEventListener('mousedown', onClickOutside)
    document.addEventListener('keydown', onEscape)
    window.addEventListener('scroll', onScroll, { passive: true, capture: true })
    return () => {
      document.removeEventListener('mousedown', onClickOutside)
      document.removeEventListener('keydown', onEscape)
      window.removeEventListener('scroll', onScroll, true)
    }
  }, [open])

  // Después de los hooks: un model desconocido no debe cambiar el orden en que se llaman.
  if (!meta) return null

  if (variant === 'inline') {
    return (
      <div ref={ref} style={{ position: 'absolute', top: 10, right: 10, zIndex: 2 }}>
        <button
          ref={buttonRef}
          type="button"
          onClick={() => setOpen(v => !v)}
          aria-label={`Modelo de datos: ${meta.label} · ${meta.org}. Tap para más info.`}
          aria-haspopup="dialog"
          aria-expanded={open}
          aria-controls={open ? popoverId : undefined}
          className="text-xs font-medium px-2 py-1 rounded-full flex items-center gap-1 min-h-[44px] transition-opacity hover:opacity-100"
          style={{
            background: `${meta.color}1f`,
            color: meta.color,
            border: `1px solid ${meta.color}55`,
            opacity: 0.9,
          }}
        >
          <span aria-hidden="true" className="size-1.5 shrink-0 rounded-full" style={{ background: meta.color }} />
          {meta.label}
        </button>
        {open && <ModelPopover id={popoverId} popRef={popoverRef} meta={meta} triggerRef={buttonRef} />}
      </div>
    )
  }

  if (variant === 'header') {
    return (
      <div ref={ref} className="relative inline-block">
        <button
          ref={buttonRef}
          type="button"
          onClick={() => setOpen(v => !v)}
          aria-label={`Modelo: ${meta.label} · ${meta.org}. Tap para más info.`}
          aria-haspopup="dialog"
          aria-expanded={open}
          aria-controls={open ? popoverId : undefined}
          className="text-xs font-medium px-2.5 py-1 rounded-full inline-flex items-center gap-1.5 min-h-[44px] transition-opacity hover:opacity-100"
          style={{
            background: `${meta.color}14`,
            color: meta.color,
            border: `1px solid ${meta.color}44`,
          }}
        >
          <span aria-hidden="true" className="size-1.5 shrink-0 rounded-full" style={{ background: meta.color }} />
          {meta.label}
          <span>· {meta.org}</span>
          <Info size={10} aria-hidden="true" style={{ opacity: 0.5 }} />
        </button>
        {open && <ModelPopover id={popoverId} popRef={popoverRef} meta={meta} triggerRef={buttonRef} />}
      </div>
    )
  }

  return null
}

/**
 * Posición calculada contra el trigger real y clampeada a los bordes del viewport (position:fixed).
 *
 * Se renderiza en un portal a `body`: con `position:fixed`, cualquier ancestro con `transform`
 * (FadeContent, BorderGlow) pasa a ser el bloque contenedor y el popover aparecía a cientos de
 * píxeles del botón. Al abrir recibe el foco (queda anunciado como diálogo); con Escape vuelve al botón.
 */
function ModelPopover({
  id,
  meta,
  triggerRef,
  popRef,
}: {
  id: string
  meta: ModelMeta
  triggerRef: React.RefObject<HTMLButtonElement | null>
  popRef: React.RefObject<HTMLDivElement | null>
}) {
  const [pos, setPos] = useState<{ top: number; left: number } | null>(null)

  useLayoutEffect(() => {
    const trigger = triggerRef.current
    const pop = popRef.current
    if (!trigger || !pop) return
    const margin = 16
    const gap = 8
    const triggerRect = trigger.getBoundingClientRect()
    const popWidth = pop.offsetWidth
    const maxLeft = Math.max(margin, window.innerWidth - popWidth - margin)
    const left = Math.min(Math.max(triggerRect.left, margin), maxLeft)
    setPos({ top: triggerRect.bottom + gap, left })
  }, [triggerRef, popRef])

  // Ya posicionado y visible: el foco pasa al diálogo.
  useEffect(() => {
    if (pos) popRef.current?.focus({ preventScroll: true })
  }, [pos, popRef])

  return createPortal(
    <div
      ref={popRef}
      id={id}
      role="dialog"
      aria-label={`Información sobre ${meta.label}`}
      tabIndex={-1}
      className="fixed w-64 max-w-[calc(100vw-2rem)] rounded-xl p-3 text-xs shadow-xl z-50 outline-none"
      style={{
        background: 'var(--color-card)',
        border: `1px solid ${meta.color}55`,
        color: 'var(--color-foreground)',
        top: pos?.top ?? 0,
        left: pos?.left ?? 0,
        visibility: pos ? 'visible' : 'hidden',
      }}
    >
      {/* Header */}
      <div className="flex items-center gap-2 mb-2">
        <span aria-hidden="true" style={{ color: meta.color, fontSize: '0.75rem' }}>●</span>
        <span className="font-semibold">{meta.label}</span>
        <span style={{ color: 'var(--color-muted-foreground)' }}>· {meta.org}</span>
      </div>

      {/* Descripción */}
      <p style={{ color: 'var(--color-muted-foreground)', lineHeight: 1.5 }}>
        {meta.description}
      </p>

      {/* Fiabilidad y frecuencia: cada dato se muestra solo si el modelo lo tiene */}
      {(meta.reliability || meta.updateFreq) && (
        <div
          className="mt-2 pt-2 space-y-0.5"
          style={{ borderTop: `1px solid ${meta.color}22` }}
        >
          {meta.reliability && (
            <p>
              <span style={{ color: 'var(--color-muted-foreground)' }}>Fiabilidad: </span>
              {meta.reliability}
            </p>
          )}
          {meta.updateFreq && (
            <p>
              <span style={{ color: 'var(--color-muted-foreground)' }}>Actualiza: </span>
              {meta.updateFreq}
            </p>
          )}
        </div>
      )}
    </div>,
    document.body,
  )
}
