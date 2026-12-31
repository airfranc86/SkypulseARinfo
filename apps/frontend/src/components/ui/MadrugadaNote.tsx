import { MADRUGADA_NOTE } from '@/lib/madrugada'

export function MadrugadaNote() {
  return (
    <p className="text-xs" style={{ color: 'var(--color-muted-foreground)' }}>
      {MADRUGADA_NOTE}
    </p>
  )
}
