/**
 * Motion and placement decisions for the app shell, kept pure so they can be tested
 * without a browser (the components only read the preferences and call these).
 */

/** Viewport width from which the decorative Threads background is allowed (Tailwind `lg`). */
export const DESKTOP_MEDIA_QUERY = '(min-width: 1024px)'

export interface MotionPreferences {
  /** `prefers-reduced-motion: reduce` */
  reducedMotion: boolean
  /** `DESKTOP_MEDIA_QUERY` matches */
  isDesktop: boolean
}

/** Threads is a full-screen WebGL canvas: desktop only, and never with reduced motion. */
export function shouldShowThreads({ reducedMotion, isDesktop }: MotionPreferences): boolean {
  return isDesktop && !reducedMotion
}
