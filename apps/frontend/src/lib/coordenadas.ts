const degrees = (value: number) => Math.abs(value).toFixed(2).replace('.', ',')

/** "37,86° S · 71,18° O": para puntos de Argentina, siempre al sur y al oeste; la letra reemplaza al signo. */
export function southWest(lat: number, lon: number): string {
  return `${degrees(lat)}° S · ${degrees(lon)}° O`
}
