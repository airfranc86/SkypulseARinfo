import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { crearDictado, constructorDeVoz, type ConstructorVoz, type Dictado, type OrigenVoz } from '@/lib/asistente/voz'

export interface UsoDictado {
  /** The browser can dictate (false in Firefox, for example: the button is not shown). */
  soportado: boolean
  escuchando: boolean
  /** A sentence for the person about the last failure, or null. */
  error: string | null
  /** Starts or stops listening (what was said so far is still delivered when it stops). */
  alternar: () => void
  /** Throws the session away: nothing is delivered (a question was sent, the panel closed). It also drops the last error. */
  cancelar: () => void
}

/**
 * Dictation wiring for Mora's panel: `alTexto` receives each final transcript (the panel adds it to the field; it never sends).
 * `activo` false (the panel is closed) or unmounting aborts the session, so the microphone is never left open behind a hidden
 * panel. The rules are in `lib/asistente/voz.ts`.
 */
export function useDictado(activo: boolean, alTexto: (texto: string) => void): UsoDictado {
  const [escuchando, setEscuchando] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const alTextoRef = useRef(alTexto)
  useEffect(() => {
    alTextoRef.current = alTexto
  }, [alTexto])

  const Reconocimiento = useMemo<ConstructorVoz | null>(
    () => (typeof window === 'undefined' ? null : constructorDeVoz(window as Window & OrigenVoz)),
    [],
  )
  const dictado = useMemo<Dictado | null>(
    () =>
      Reconocimiento
        ? crearDictado(Reconocimiento, {
            alEmpezar: () => {
              setError(null)
              setEscuchando(true)
            },
            alTexto: (texto) => alTextoRef.current(texto),
            alError: setError,
            alTerminar: () => setEscuchando(false),
          })
        : null,
    [Reconocimiento],
  )

  useEffect(() => {
    if (!activo) dictado?.abortar()
    return () => dictado?.abortar()
  }, [activo, dictado])

  // A microphone error belongs to the press that failed: once a question is sent it is stale and must not stay under the field.
  const cancelar = useCallback(() => {
    dictado?.abortar()
    setError(null)
  }, [dictado])

  const alternar = useCallback(() => {
    if (!dictado) return
    if (escuchando) dictado.detener()
    else dictado.iniciar()
  }, [dictado, escuchando])

  return { soportado: Reconocimiento !== null, escuchando, error, alternar, cancelar }
}
