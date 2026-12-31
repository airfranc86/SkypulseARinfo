import { DECISION_SHORTCUTS } from './landingNow.ts'
import { TOOL_FAMILIES } from './toolRegistry.ts'

const SHORTCUT_PATHS = new Set(DECISION_SHORTCUTS.map((shortcut) => shortcut.to))

/** The catalog of Inicio: every tool that is not already one of the shortcuts above it. */
export const LANDING_FAMILIES = TOOL_FAMILIES
  .map(({ family, tools }) => ({ family, tools: tools.filter((tool) => !SHORTCUT_PATHS.has(tool.path)) }))
  .filter(({ tools }) => tools.length > 0)
