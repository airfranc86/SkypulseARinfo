import { useEffect, useState } from 'react'

const CLOCK_TICK_MS = 60_000

/** Current time, refreshed every minute so ages keep counting and "Hoy" moves at midnight while the page stays open. */
export function useMinuteClock(): number {
  const [nowMs, setNowMs] = useState(() => Date.now())
  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now()), CLOCK_TICK_MS)
    return () => window.clearInterval(id)
  }, [])
  return nowMs
}
