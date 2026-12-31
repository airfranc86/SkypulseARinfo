import type { CSSProperties } from 'react'
import { Link } from 'react-router-dom'
import { FadeContent } from '@/components/animated/FadeContent'
import { NowCard } from '@/components/landing/NowCard'
import { DecisionShortcuts } from '@/components/landing/DecisionShortcuts'
import type { LocationState } from '@/hooks/useLocation'
import { CARD_ALPHA } from '@/lib/navContrast'
import { LANDING_FAMILIES } from '@/lib/landingCatalog'
import { GROUP_HEADING, type Tool, type ToolFamily } from '@/lib/toolRegistry'

interface LandingProps {
  location: LocationState | null
  /** The city on screen is the Buenos Aires default (nobody chose a city nor shared the location). */
  isFallback: boolean
  onDetectLocation: () => void
  geoLoading: boolean
}

export function Landing({ location, isFallback, onDetectLocation, geoLoading }: LandingProps) {
  return (
    <div className="relative pb-8">
      {/* "Now" first (FRA-333, direction A): the city's weather and the everyday decisions.
          Outside FadeContent so it shows at once and the skeleton never fades in. */}
      <div className="relative">
        <NowCard location={location} isFallback={isFallback} onDetectLocation={onDetectLocation} geoLoading={geoLoading} />
        <DecisionShortcuts />
      </div>

      <FadeContent>
        {/* Tool catalog, one group per family, with the same colors as the menu */}
        <div className="mt-10 flex flex-col gap-10">
          {LANDING_FAMILIES.map(({ family, tools }) => (
            <ToolGroup key={family.id} family={family} tools={tools} />
          ))}
        </div>

        {/* Brand: after the catalog, so it no longer splits the page between the weather and the tools. */}
        <div className="mt-14 mb-2 text-center">
          <h1
            className="text-4xl sm:text-5xl font-semibold tracking-tight mb-3"
            style={{ fontFamily: 'var(--font-serif)', color: 'var(--color-foreground)' }}
          >
            Sky<span style={{ color: 'var(--color-primary)' }}>Pulse</span>
          </h1>

          <p
            className="text-base sm:text-lg font-medium mb-3"
            style={{ color: 'var(--color-foreground)' }}
          >
            Meteorología que se entiende y se usa.
          </p>

          <p
            className="text-sm sm:text-base max-w-md mx-auto leading-relaxed"
            style={{ color: 'var(--color-muted-foreground)' }}
          >
            Convierte datos del cielo en respuestas concretas para el día a día.
            Sin tecnicismos, sin ambigüedad.
          </p>
        </div>
      </FadeContent>
    </div>
  )
}

/** Two or four cards fill a row; three go three per row. */
const gridColumns = (count: number) =>
  count === 2 ? 'sm:grid-cols-2' : count === 4 ? 'sm:grid-cols-2 lg:grid-cols-4' : 'sm:grid-cols-2 lg:grid-cols-3'

function ToolGroup({ family, tools }: { family: ToolFamily; tools: readonly Tool[] }) {
  const headingId = `grupo-${family.id}`
  return (
    <section aria-labelledby={headingId}>
      {/* Neutral heading: a group can mix legacy colors and "Estratos" layers. */}
      <h2
        id={headingId}
        className="mb-3 text-xs font-medium tracking-widest uppercase"
        style={{ color: `${GROUP_HEADING.color}${GROUP_HEADING.alpha}` }}
      >
        {family.title}
      </h2>
      <div className={`grid grid-cols-1 gap-3 sm:gap-4 ${gridColumns(tools.length)}`}>
        {tools.map((tool) => <ToolCard key={tool.path} tool={tool} />)}
      </div>
    </section>
  )
}

/**
 * Card colors travel as custom properties; `.tool-card` in index.css applies them (hover and focus
 * included). No layer tag or altimeter strip: the section already groups the cards, and the extra
 * pill competed with the forecast (visual hierarchy audit, 15/12/2026).
 */
function ToolCard({ tool }: { tool: Tool }) {
  const { path, Icon, title, description, colors } = tool
  const { accent } = colors
  const style = {
    '--tool-border': `${accent}${CARD_ALPHA.border.idle}`,
    '--tool-border-active': `${accent}${CARD_ALPHA.border.active}`,
    '--tool-tint-active': `${accent}${CARD_ALPHA.tint.active}`,
  } as CSSProperties
  return (
    <Link
      to={path}
      className="tool-card flex gap-4 rounded-xl p-5 sm:flex-col sm:gap-3.5"
      style={style}
    >
      <div
        className="size-10 rounded-[10px] flex items-center justify-center shrink-0"
        style={{ background: `${accent}${CARD_ALPHA.iconTile}`, color: accent }}
      >
        <Icon size={20} aria-hidden="true" />
      </div>
      <div className="min-w-0">
        <h3 className="font-semibold mb-1" style={{ color: 'var(--color-foreground)' }}>
          {title}
        </h3>
        <p className="text-sm leading-snug" style={{ color: 'var(--color-muted-foreground)' }}>
          {description}
        </p>
      </div>
    </Link>
  )
}
