/**
 * MenuPrincipal: the site menu. One button in the header opens a still panel with every tool, grouped like
 * the landing (the families come from the tool registry). It replaces the two animated pill rows: nothing in
 * it moves on its own, and keyboard and screen reader users get a plain list of links.
 *
 * The panel closes when a destination is chosen, on Escape (focus goes back to the button) and on a press
 * outside of it.
 */
import { useEffect, useRef, useState, type ReactNode, type RefObject } from 'react'
import { NavLink } from 'react-router-dom'
import { Menu, X } from 'lucide-react'
import { GROUP_HEADING, TOOL_FAMILIES, type Tool, type ToolFamily } from '@/lib/toolRegistry'

const PANEL_ID = 'menu-principal'

const FOCUS_RING =
  'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[color:var(--color-primary)]'

interface MenuPrincipalProps {
  /** Small marks beside a link, by route (for example the active volcano alert). */
  badges?: Readonly<Record<string, ReactNode>>
}

export function MenuPrincipal({ badges = {} }: MenuPrincipalProps) {
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)

  useCloseOnOutsideOrEscape(open, root, button, setOpen)

  const Icon = open ? X : Menu

  return (
    <div ref={root} className="shrink-0">
      <button
        ref={button}
        type="button"
        aria-label="Menú"
        aria-expanded={open}
        aria-controls={PANEL_ID}
        onClick={() => setOpen((value) => !value)}
        className={`inline-flex min-h-11 items-center gap-2 rounded-full border border-[var(--color-border)] px-3 text-sm font-medium text-[var(--color-foreground)] hover:bg-[var(--color-muted)] ${FOCUS_RING}`}
      >
        <Icon size={20} strokeWidth={1.75} aria-hidden="true" />
        <span aria-hidden="true" className="hidden sm:inline">Menú</span>
      </button>

      {open && (
        <nav
          id={PANEL_ID}
          aria-label="Navegación principal"
          className="absolute inset-x-0 top-full max-h-[calc(100svh-5rem)] overflow-y-auto overscroll-contain border-b border-[var(--color-border)] bg-[var(--color-background)] motion-safe:animate-[menuDrop_180ms_cubic-bezier(0.16,1,0.3,1)]"
        >
          <div className="mx-auto grid max-w-5xl gap-5 px-4 py-4 sm:grid-cols-2 lg:grid-cols-4">
            {TOOL_FAMILIES.map(({ family, tools }) => (
              <MenuGroup key={family.id} family={family} tools={tools} badges={badges} onPick={() => setOpen(false)} />
            ))}
          </div>
        </nav>
      )}
    </div>
  )
}

/** While the panel is open, a press outside it or Escape closes it; Escape also returns focus to the button. */
function useCloseOnOutsideOrEscape(
  open: boolean,
  root: RefObject<HTMLDivElement | null>,
  button: RefObject<HTMLButtonElement | null>,
  setOpen: (open: boolean) => void,
) {
  useEffect(() => {
    if (!open) return
    const onPointerDown = (event: PointerEvent) => {
      if (event.target instanceof Node && !root.current?.contains(event.target)) setOpen(false)
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      setOpen(false)
      button.current?.focus()
    }
    document.addEventListener('pointerdown', onPointerDown)
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('pointerdown', onPointerDown)
      document.removeEventListener('keydown', onKeyDown)
    }
  }, [open, root, button, setOpen])
}

interface MenuGroupProps {
  family: ToolFamily
  tools: readonly Tool[]
  badges: Readonly<Record<string, ReactNode>>
  /** A destination was chosen: the panel closes. */
  onPick: () => void
}

/** One family: its heading, then its links. Hover is a lighter tint than the current page, so both read apart. */
function MenuGroup({ family, tools, badges, onPick }: MenuGroupProps) {
  const headingId = `menu-${family.id}`
  return (
    <div>
      <p
        id={headingId}
        className="mb-1 text-xs font-medium uppercase tracking-widest"
        style={{ color: `${GROUP_HEADING.color}${GROUP_HEADING.alpha}` }}
      >
        {family.title}
      </p>
      <ul role="list" aria-labelledby={headingId} className="flex flex-col">
        {tools.map(({ id, path, label, Icon: ToolIcon, colors }) => (
          <li key={id}>
            <NavLink
              to={path}
              onClick={onPick}
              className={`flex min-h-11 items-center gap-2.5 rounded-lg px-2 text-sm text-[var(--color-foreground)] hover:bg-[var(--color-muted)]/50 aria-[current=page]:bg-[var(--color-muted)] aria-[current=page]:font-semibold ${FOCUS_RING}`}
            >
              <ToolIcon size={18} strokeWidth={1.75} aria-hidden="true" style={{ color: colors.accent }} />
              <span className="relative">
                {label}
                {badges[path]}
              </span>
            </NavLink>
          </li>
        ))}
      </ul>
    </div>
  )
}
