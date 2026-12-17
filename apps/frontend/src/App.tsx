import {
  lazy, Suspense, useEffect, useMemo, useState, useSyncExternalStore,
  type MouseEvent as ReactMouseEvent, type ReactNode,
} from 'react'
import { BrowserRouter, Routes, Route, Navigate, Link } from 'react-router-dom'
import { QueryClient, QueryClientProvider, QueryCache } from '@tanstack/react-query'
import { ReactQueryDevtools } from '@tanstack/react-query-devtools'
import { Analytics } from '@vercel/analytics/react'
import { useLocation as useLocationState } from '@/hooks/useLocation'
import { useReducedMotion } from '@/hooks/useReducedMotion'
import { isClientError, useVolcanes } from '@/hooks/useWeather'
import { volcanNavBadge } from '@/lib/volcanStatus'
import { useGTMPageView } from '@/hooks/useGTMPageView'
import { usePageTitle } from '@/hooks/usePageTitle'
import { useRenovarAvisos } from '@/hooks/useRenovarAvisos'
import { LocationPicker } from '@/components/LocationPicker'
import { CampanaAvisos } from '@/components/alertas/CampanaAvisos'
import { leerConfigAlertas } from '@/lib/alertas/config'
import { leerConfigAsistente } from '@/lib/asistente/config'
import { getConsent, setConsent, loadGTM, type ConsentStatus } from '@/lib/consent'
import { DESKTOP_MEDIA_QUERY, shouldShowThreads } from '@/lib/motionPreference'
import { navRow, type Tool } from '@/lib/toolRegistry'
import { CookieConsentBanner } from '@/components/ui/CookieConsentBanner'
import { ErrorBoundary } from '@/components/ui/ErrorBoundary'
import {
  ModelStatusProvider,
  type ModelCategory,
  type ModelStatusAction,
} from '@/contexts/ModelStatusContext'
import { useModelStatusDispatch } from '@/hooks/useModelStatus'
import { DATA_PAGE_PATH, OPEN_METEO_URL } from '@/lib/siteLinks'
import { CafecitoButton } from '@/components/ui/CafecitoButton'
import { InfiniteNavRail, type NavRailItem } from '@/components/ui/InfiniteNavRail'
import { ScrollToTopBubble } from '@/components/ui/ScrollToTopBubble'

// Static imports — critical path (landing + primary forecast)
import { Landing } from '@/pages/Landing'
import { PrevisionClima } from '@/pages/PrevisionClima'

// Threads es un fondo decorativo WebGL (librería `ogl`) sin valor funcional —
// lazy para que no pese en el bundle crítico de ninguna ruta.
const Threads = lazy(() => import('@/components/animated/Threads').then(m => ({ default: m.Threads })))

// Lazy imports — secondary pages (code-split for faster initial load)
const TenderRopa  = lazy(() => import('@/pages/TenderRopa').then(m => ({ default: m.TenderRopa })))
const CotaDeNieve = lazy(() => import('@/pages/CotaDeNieve').then(m => ({ default: m.CotaDeNieve })))
const Terremotos  = lazy(() => import('@/pages/Terremotos').then(m => ({ default: m.Terremotos })))
const LavarCoche  = lazy(() => import('@/pages/LavarCoche').then(m => ({ default: m.LavarCoche })))
const Lluvias     = lazy(() => import('@/pages/Lluvias').then(m => ({ default: m.Lluvias })))
const Radar       = lazy(() => import('@/pages/Radar').then(m => ({ default: m.Radar })))
const MapaPresion = lazy(() => import('@/pages/MapaPresion').then(m => ({ default: m.MapaPresion })))
const Desastres   = lazy(() => import('@/pages/Desastres').then(m => ({ default: m.Desastres })))
const Nubes       = lazy(() => import('@/pages/Nubes').then(m => ({ default: m.Nubes })))
const Metar       = lazy(() => import('@/pages/Metar').then(m => ({ default: m.Metar })))
const Volcanes    = lazy(() => import('@/pages/Volcanes').then(m => ({ default: m.Volcanes })))
const Incendios   = lazy(() => import('@/pages/Incendios').then(m => ({ default: m.Incendios })))
const Niebla        = lazy(() => import('@/pages/Niebla').then(m => ({ default: m.Niebla })))
const HacerDeporte  = lazy(() => import('@/pages/HacerDeporte').then(m => ({ default: m.HacerDeporte })))
const AltitudDensidad = lazy(() => import('@/pages/AltitudDensidad').then(m => ({ default: m.AltitudDensidad })))
const Cizalladura = lazy(() => import('@/pages/Cizalladura').then(m => ({ default: m.Cizalladura })))
const Alertas       = lazy(() => import('@/pages/Alertas').then(m => ({ default: m.Alertas })))
const Privacidad    = lazy(() => import('@/pages/Privacidad').then(m => ({ default: m.Privacidad })))
const DatosFuentes  = lazy(() => import('@/pages/DatosFuentes').then(m => ({ default: m.DatosFuentes })))
const Preguntale = import.meta.env.DEV ? lazy(() => import('@/pages/Preguntale').then(m => ({ default: m.Preguntale }))) : null
const BotonAsistente = lazy(() => import('@/components/asistente/BotonAsistente').then(m => ({ default: m.BotonAsistente })))
const NotFound      = lazy(() => import('@/pages/NotFound').then(m => ({ default: m.NotFound })))

// ── queryKey → ModelCategory map ─────────────────────────────────────────────

const KEY_MAP: Record<string, ModelCategory> = {
  'weather-current':    'weather',
  'weather-dashboard':  'weather',
  'tender-ropa':        'forecast',
  'hacer-deporte':      'forecast',
  'sensacion-termica':  'forecast',
  'cota-de-nieve':      'forecast',
  'lavar-coche':        'forecast',
  'laundry-forecast':   'forecast',
  'niebla':             'forecast',
  'earthquakes':        'earthquakes',
  'fire-danger':        'forecast',
}

function extractSource(data: unknown, queryKey0: string): string | null {
  const d = data as Record<string, unknown> | null
  if (d == null) return null
  const fromMeta = (d['meta'] as Record<string, unknown> | undefined)?.['source']
  if (typeof fromMeta === 'string') return fromMeta
  if (typeof d['source'] === 'string') return d['source']
  // No source field — deduce from key
  if (queryKey0 === 'earthquakes') {
    // Check actual event source (emsc or usgs) now that EMSC is primary
    const events = (d as { events?: Array<{ source?: string }> })?.events
    if (Array.isArray(events) && events.length > 0) return events[0]?.source ?? 'usgs'
    return 'usgs'
  }
  if (queryKey0 === 'niebla') return typeof d['source'] === 'string' ? d['source'] : 'openmeteo'
  return null
}

// ── QueryClient — reports each query's source to the model status context ────

function createQueryClient(dispatch: (action: ModelStatusAction) => void): QueryClient {
  return new QueryClient({
    queryCache: new QueryCache({
      onSuccess: (data, query) => {
        const key0 = query.queryKey[0] as string
        const category = KEY_MAP[key0]
        if (!category) return
        const source = extractSource(data, key0)
        if (source !== null) {
          dispatch({ type: 'SET_SOURCE', category, source })
        }
      },
      onError: (_error, query) => {
        const category = KEY_MAP[query.queryKey[0] as string]
        if (!category) return
        dispatch({ type: 'SET_ERROR', category })
      },
    }),
    defaultOptions: {
      queries: {
        // 4xx (validación, ICAO inválido, rate limit) es permanente para el mismo
        // request — reintentar no cambia el resultado, solo agrega latencia.
        retry: (failureCount: number, error: Error) => (isClientError(error) ? false : failureCount < 2),
        refetchOnWindowFocus: false,
      },
    },
  })
}

/** Holds one QueryClient for the life of the app. Must sit inside ModelStatusProvider. */
function ModelStatusQueryProvider({ children }: { children: ReactNode }) {
  const dispatch = useModelStatusDispatch()
  const [client] = useState(() => createQueryClient(dispatch))
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>
}

// ── Motion & capability preferences ──────────────────────────────────────────

function subscribeDesktop(onChange: () => void) {
  const query = window.matchMedia(DESKTOP_MEDIA_QUERY)
  query.addEventListener('change', onChange)
  return () => query.removeEventListener('change', onChange)
}

const getIsDesktop = () => window.matchMedia(DESKTOP_MEDIA_QUERY).matches

/**
 * Whether the decorative Threads shader may run: desktop width and no
 * prefers-reduced-motion, both reactive to live changes.
 */
function useShowThreads(): boolean {
  const reducedMotion = useReducedMotion()
  const isDesktop = useSyncExternalStore(subscribeDesktop, getIsDesktop)
  return shouldShowThreads({ reducedMotion, isDesktop })
}

/**
 * Threads restarts its WebGL context whenever `color` changes identity, so the
 * array lives at module level instead of being rebuilt on every render.
 */
const THREADS_COLOR: [number, number, number] = [0.753, 0.612, 0.169]

// ── Storm alerts (FRA-357) ────────────────────────────────────────────────────

/**
 * Read once from the build env: the VAPID key for /alertas and the flag that shows the header bell. The
 * page itself is always reachable by URL; only the bell waits for `VITE_ALERTAS_VISIBLE === 'true'`.
 */
const CONFIG_ALERTAS = leerConfigAlertas(import.meta.env)

/**
 * Mora, the assistant. `VITE_ASISTENTE_VISIBLE === 'true'` shows her bubble. `/preguntale` is the mascot review
 * gallery, not a page for users: it exists only on the dev server (`vite`) and only with that flag, so a production
 * build never registers it (it falls through to the 404) and never ships its chunk: the lazy import only exists when `DEV` is true.
 * No menu link either way.
 */
const CONFIG_ASISTENTE = leerConfigAsistente(import.meta.env)
const GALERIA_DE_MORA = CONFIG_ASISTENTE.visible && import.meta.env.DEV

// ── Nav items ─────────────────────────────────────────────────────────────────

/**
 * Label, icon, colors and layer come from the tool registry (contrast-checked). A legacy icon takes the
 * full tool color inline; a layer icon inherits its color from `.layer-pill` (ink on the current page).
 */
const navItem = (tool: Tool): Omit<NavRailItem, 'badge'> => {
  const { path, label, Icon, colors } = tool
  return tool.look === 'layer'
    ? { to: path, label, emoji: <Icon size={15} />, colors, layer: tool.layer }
    : { to: path, label, emoji: <Icon size={15} style={{ color: colors.accent }} />, colors }
}

/** Live-data tools — require location + backend (Row 1, scrolls ←) */
const NAV_TOOLS_BASE: Omit<NavRailItem, 'badge'>[] = navRow('tools').map(navItem)

/** Reference pages (Row 2, scrolls →) */
const NAV_CATALOG: NavRailItem[] = navRow('catalog').map(navItem)

// ── Skip link ─────────────────────────────────────────────────────────────────

const MAIN_ID = 'contenido-principal'

/**
 * Moves focus to <main> by hand instead of letting the browser follow the hash:
 * the URL stays clean and no extra page view reaches the router or analytics.
 */
function skipToContent(event: ReactMouseEvent<HTMLAnchorElement>) {
  event.preventDefault()
  document.getElementById(MAIN_ID)?.focus()
}

// ── Layout pieces ────────────────────────────────────────────────────────────

/** The tools row of the nav, with the reactive Volcanes badge. */
function useNavTools(): NavRailItem[] {
  const { data: volcanesData } = useVolcanes()

  // T-11: memoize to avoid new array/element references on every location update
  // FRA-343: a volcano without data ('sin_datos') never lights the badge nor sets its color.
  const volcanBadge = useMemo(() => volcanNavBadge(volcanesData), [volcanesData])
  const volcanAlertColor = volcanBadge.color

  // Inject reactive Volcanes badge into the tools row
  const navTools = useMemo(
    () => NAV_TOOLS_BASE.map(item =>
      item.to === '/volcanes' && volcanBadge.show
        ? {
            ...item,
            badge: (
              <span
                aria-label="Alerta volcánica activa"
                style={{
                  position: 'absolute' as const,
                  top: '-5px',
                  right: '-7px',
                  width: '7px',
                  height: '7px',
                  borderRadius: '50%',
                  background: volcanAlertColor,
                  animation: 'pulse 1.5s cubic-bezier(0.4,0,0.6,1) infinite',
                }}
              />
            ),
          }
        : item
    ),
    [volcanBadge.show, volcanAlertColor],
  )

  return navTools
}

/** Decorative shader — only on desktop (min-width: 1024px) + no prefers-reduced-motion. */
function ThreadsBackground() {
  const showThreads = useShowThreads()
  if (!showThreads) return null
  // Si el shader falla (sin WebGL), se pierde el fondo y nada más: antes se desmontaba la app entera.
  return (
    <ErrorBoundary silent>
      <div
        aria-hidden="true"
        style={{
          position: 'fixed', inset: 0,
          zIndex: 0, pointerEvents: 'none',
          opacity: 0.28,
        }}
      >
        <Suspense fallback={null}>
          <Threads
            color={THREADS_COLOR}
            amplitude={2}
            distance={0.3}
            enableMouseInteraction={false}
          />
        </Suspense>
      </div>
    </ErrorBoundary>
  )
}

type LocationState = ReturnType<typeof useLocationState>

type AppHeaderProps = Pick<LocationState, 'geoLoading' | 'geoError' | 'selectCity' | 'detectLocation'> & {
  navTools: NavRailItem[]
}

function AppHeader({ navTools, geoLoading, geoError, selectCity, detectLocation }: AppHeaderProps) {
  return (
    <header className="sticky top-0 z-40 border-b border-[var(--color-border)] bg-[var(--color-background)]/95 backdrop-blur supports-[backdrop-filter]:bg-[var(--color-background)]/60">
      {/* Logo + LocationPicker: row always, logo shrinks, picker fills remaining space */}
      <div className="max-w-5xl mx-auto px-4 py-3 flex items-center gap-3">
        <Link to="/" className="flex items-center gap-2 shrink-0">
          <img
            src="/Logo.png"
            alt="SkyPulse"
            className="h-11 w-11 object-cover rounded-full"
          />
          <span
            className="text-xs font-medium tracking-widest uppercase hidden sm:block"
            style={{ color: 'var(--color-primary)', fontFamily: 'var(--font-sans)', letterSpacing: '0.12em' }}
          >
            SkyPulse
          </span>
        </Link>
        <div className="flex-1 min-w-0">
          <LocationPicker
            label="Buscar ciudad..."
            onSelectCity={selectCity}
            onDetectLocation={detectLocation}
            geoLoading={geoLoading}
          />
        </div>
        {CONFIG_ALERTAS.visible && <CampanaAvisos />}
      </div>
      {/* Location error, in gray: the city on screen still works, so it is a note and not a failure.
          In the header flow, so it pushes the nav down instead of covering it.
          The status region is always mounted so screen readers announce the text when it appears. */}
      <div role="status" className="max-w-5xl mx-auto px-4">
        {geoError && (
          <p className="-mt-1 pb-2 text-xs text-[var(--color-muted-foreground)]">{geoError}</p>
        )}
      </div>
      <InfiniteNavRail tools={navTools} catalog={NAV_CATALOG} />
    </header>
  )
}

function AppRoutes({ location, isFallback }: Pick<LocationState, 'location' | 'isFallback'>) {
  return (
    <main
      id={MAIN_ID}
      tabIndex={-1}
      className="flex-1 max-w-5xl mx-auto w-full px-4 py-6 max-[1088px]:overflow-x-clip focus:outline-none"
    >
      <ErrorBoundary fallbackMessage="Algo falló al mostrar esta página.">
        <Suspense fallback={<div className="flex items-center justify-center h-40 text-[var(--color-muted-foreground)]">Cargando…</div>}>
          <Routes>
            <Route path="/" element={<Landing location={location} isFallback={isFallback} />} />
            <Route path="/prevision" element={<PrevisionClima location={location} />} />
            {/* Con tilde, como se escribe a mano. */}
            <Route path="/previsión" element={<Navigate to="/prevision" replace />} />
            <Route path="/tender-ropa" element={<TenderRopa location={location} />} />
            <Route path="/sensacion-termica" element={<Navigate to="/prevision" replace />} />
            <Route path="/cota-de-nieve" element={<CotaDeNieve location={location} />} />
            <Route path="/hacer-deporte" element={<HacerDeporte location={location} />} />
            <Route path="/terremotos" element={<Terremotos location={location} />} />
            <Route path="/volcanes"   element={<Volcanes />} />
            <Route path="/incendios"  element={<Incendios location={location} />} />
            <Route path="/lavar-auto" element={<LavarCoche location={location} />} />
            <Route path="/lavar-coche" element={<Navigate to="/lavar-auto" replace />} />
            <Route path="/lluvias" element={<Lluvias />} />
            <Route path="/radar" element={<Radar />} />
            <Route path="/mapa" element={<MapaPresion location={location} />} />
            <Route path="/desastres" element={<Desastres />} />
            <Route path="/nubes" element={<Nubes />} />
            <Route path="/metar" element={<Metar />} />
            <Route path="/niebla" element={<Niebla location={location} />} />
            <Route path="/altitud-de-densidad" element={<AltitudDensidad />} />
            <Route path="/cizalladura" element={<Cizalladura location={location} />} />
            <Route path="/alertas" element={<Alertas location={location} config={CONFIG_ALERTAS} />} />
            <Route path="/privacidad" element={<Privacidad />} />
            <Route path={DATA_PAGE_PATH} element={<DatosFuentes />} />
            {GALERIA_DE_MORA && Preguntale && <Route path="/preguntale" element={<Preguntale />} />}
            <Route path="*" element={<NotFound />} />
          </Routes>
        </Suspense>
      </ErrorBoundary>
    </main>
  )
}

/** FRA-347: no model names here — the credit and the page that explains the sources instead. */
function AppFooter() {
  return (
    <footer className="border-t border-[var(--color-border)] px-4 pt-3 pb-24 sm:pb-3 text-center text-xs text-[var(--color-muted-foreground)]">
      <p className="flex flex-wrap items-center justify-center gap-x-2">
        <span>Datos: SkyPulse</span>
        <span aria-hidden="true" className="hidden sm:inline">·</span>
        <span className="inline-flex items-center">
          Datos del tiempo:&nbsp;
          <a
            href={OPEN_METEO_URL}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex min-h-[44px] items-center px-1 underline hover:opacity-80"
          >
            Open-Meteo.com
          </a>
        </span>
        <span aria-hidden="true" className="hidden sm:inline">·</span>
        <Link to={DATA_PAGE_PATH} className="inline-flex min-h-[44px] items-center px-1 underline hover:opacity-80">
          De dónde salen los datos
        </Link>
      </p>
      <p className="flex flex-wrap items-center justify-center gap-x-2">
        <CafecitoButton />
        <span aria-hidden="true" className="hidden sm:inline">·</span>
        <Link to="/privacidad" className="inline-flex min-h-[44px] items-center px-1 underline hover:opacity-80">
          Política de privacidad
        </Link>
      </p>
    </footer>
  )
}

// ── RootLayout — wired to the ModelStatusProvider ─────────────────────────────

interface RootLayoutProps {
  /** The cookie banner is open: it covers the bottom corners, so Mora's bubble waits. */
  bannerDeCookiesAbierto: boolean
}

function RootLayout(props: RootLayoutProps) {
  const { location, isFallback, geoLoading, geoError, selectCity, detectLocation } =
    useLocationState()
  const navTools = useNavTools()

  usePageTitle()
  useGTMPageView()
  // Silent: renews the push subscription only when the person already activated the alerts.
  useRenovarAvisos(CONFIG_ALERTAS)

  return (
    <div className="flex flex-col min-h-svh bg-[var(--color-background)]">
      <a href={`#${MAIN_ID}`} className="skip-link" onClick={skipToContent}>
        Saltar al contenido
      </a>
      <ThreadsBackground />
      <AppHeader
        navTools={navTools}
        geoLoading={geoLoading}
        geoError={geoError}
        selectCity={selectCity}
        detectLocation={detectLocation}
      />
      <AppRoutes location={location} isFallback={isFallback} />
      <AppFooter />
      <ScrollToTopBubble />
      {CONFIG_ASISTENTE.visible && (
        <Suspense fallback={null}>
          <BotonAsistente lat={location?.lat ?? null} lon={location?.lon ?? null} oculto={props.bannerDeCookiesAbierto} />
        </Suspense>
      )}
    </div>
  )
}

// ── App — top-level provider tree ─────────────────────────────────────────────

export default function App() {
  const [consent, setConsentState] = useState<ConsentStatus>(() => getConsent())

  useEffect(() => {
    if (consent === 'accepted') loadGTM()
  }, [consent])

  const handleAccept = () => {
    setConsent('accepted')
    setConsentState('accepted')
  }
  const handleReject = () => {
    setConsent('rejected')
    setConsentState('rejected')
  }

  return (
    <ModelStatusProvider>
      <ModelStatusQueryProvider>
        <BrowserRouter>
          <RootLayout bannerDeCookiesAbierto={consent === null} />
          {consent === 'accepted' && <Analytics />}
          {consent === null && <CookieConsentBanner onAccept={handleAccept} onReject={handleReject} />}
        </BrowserRouter>
        {import.meta.env.DEV && <ReactQueryDevtools initialIsOpen={false} />}
      </ModelStatusQueryProvider>
    </ModelStatusProvider>
  )
}
