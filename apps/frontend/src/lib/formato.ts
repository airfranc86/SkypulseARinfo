/** One way to write numbers in the whole app: decimal comma and a dot for thousands, from 1.000 on. */
const FORMATS = new Map<number, Intl.NumberFormat>()

/** "14,5", "6,0", "2.246". `decimals` digits are always shown; a value that rounds to zero has no sign. */
export function formatNumber(value: number, decimals = 0): string {
  let format = FORMATS.get(decimals)
  if (!format) {
    format = new Intl.NumberFormat('es-AR', {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
      useGrouping: true,
      signDisplay: 'negative',
    })
    FORMATS.set(decimals, format)
  }
  return format.format(value)
}
