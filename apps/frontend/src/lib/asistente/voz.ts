/**
 * Dictation for Mora's panel: speak the question instead of typing it. Pure logic around the browser's speech service
 * (`SpeechRecognition`, with its `webkit` name in Safari and old Chrome), so `node --test` covers it with a fake one. The
 * hook (`hooks/useDictado.ts`) and the button are only wiring.
 *
 * Rules: the text goes into the field and the person taps "Preguntar" (it never sends by itself: a misheard word must not
 * spend one of the 20 daily questions); only final results are used; one session per press; the audio is processed by the
 * browser's vendor, never by SkyPulse (the privacy policy and the first-use notice say so).
 */
import { MAX_PREGUNTA } from './cliente.ts'
import { textoDeErrorDeVoz } from './copy.ts'

/** The part of the browser's `SpeechRecognition` that is used (the DOM typings do not ship it everywhere). */
export interface ReconocimientoVoz {
  lang: string
  continuous: boolean
  interimResults: boolean
  maxAlternatives: number
  onresult: ((evento: EventoResultadoVoz) => void) | null
  onerror: ((evento: { error: string }) => void) | null
  onend: (() => void) | null
  start(): void
  stop(): void
  abort(): void
}

export interface EventoResultadoVoz {
  resultIndex: number
  results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }>
}

export type ConstructorVoz = new () => ReconocimientoVoz

/** Argentine Spanish: the recognizer picks the right accent and vocabulary ("pronóstico", "finde"). */
export const IDIOMA_DICTADO = 'es-AR'

/** Where the browser keeps its speech constructor: `window`, in practice. */
export type OrigenVoz = { SpeechRecognition?: ConstructorVoz; webkitSpeechRecognition?: ConstructorVoz }

/** The browser's speech constructor (standard or `webkit` name), or `null` where it does not exist (Firefox). */
export function constructorDeVoz(origen: OrigenVoz | undefined): ConstructorVoz | null {
  return origen?.SpeechRecognition ?? origen?.webkitSpeechRecognition ?? null
}

/** What is written plus what was dictated, with one space between them, cut to the question limit (code points). */
export function unirTexto(actual: string, dictado: string, max: number = MAX_PREGUNTA): string {
  const nuevo = dictado.trim()
  if (nuevo === '') return actual
  const unido = [actual.trim(), nuevo].filter((parte) => parte !== '').join(' ')
  return Array.from(unido).slice(0, max).join('')
}

export interface Dictado {
  /** Starts listening. Ignored while a session is already running. */
  iniciar(): void
  /** Asks the browser to finish: what was said so far is still delivered. */
  detener(): void
  /** Throws the session away (the panel closed, the page left): nothing is delivered. */
  abortar(): void
}

export interface AvisosDeDictado {
  alEmpezar: () => void
  /** The final text of this press (already trimmed, never empty). */
  alTexto: (texto: string) => void
  /** A sentence for the person, or `null` when there is nothing to say (the session was cancelled). */
  alError: (mensaje: string | null) => void
  alTerminar: () => void
}

/** The final parts of a result event, joined; empty when there is none (interim results are ignored). */
function textoFinal(evento: EventoResultadoVoz): string {
  const partes: string[] = []
  for (let i = evento.resultIndex; i < evento.results.length; i++) {
    const resultado = evento.results[i]
    if (resultado.isFinal && resultado[0]) partes.push(resultado[0].transcript.trim())
  }
  return partes.filter((parte) => parte !== '').join(' ')
}

/** One session wired to the notices; every handler is dropped by `abortar`, so a cancelled session says nothing more. */
function configurar(rec: ReconocimientoVoz, avisos: AvisosDeDictado, alAcabar: () => void): void {
  rec.lang = IDIOMA_DICTADO
  rec.continuous = false
  rec.interimResults = false
  rec.maxAlternatives = 1
  rec.onresult = (evento) => {
    const texto = textoFinal(evento)
    if (texto !== '') avisos.alTexto(texto)
  }
  // A failure ends the session too: some browsers send `end` late or never after an error, and the panel would keep
  // saying "Te escucho…" under the error. `terminada` makes that late `end` a no-op, so it cannot end a newer session.
  let terminada = false
  const terminar = () => {
    if (terminada) return
    terminada = true
    alAcabar()
    avisos.alTerminar()
  }
  rec.onerror = (evento) => {
    avisos.alError(textoDeErrorDeVoz(evento.error))
    terminar()
  }
  rec.onend = terminar
}

/** `start()` throws `InvalidStateError` while the browser is still busy with a previous session; anything else is unknown. */
function codigoDeFalloAlArrancar(error: unknown): string {
  return error instanceof Error && error.name === 'InvalidStateError' ? 'ocupado' : 'otro'
}

export function crearDictado(Reconocimiento: ConstructorVoz, avisos: AvisosDeDictado): Dictado {
  let actual: ReconocimientoVoz | null = null

  return {
    iniciar() {
      if (actual) return
      const rec = new Reconocimiento()
      configurar(rec, avisos, () => {
        actual = null
      })
      actual = rec
      try {
        rec.start()
      } catch (error) {
        actual = null
        avisos.alError(textoDeErrorDeVoz(codigoDeFalloAlArrancar(error)))
        return
      }
      avisos.alEmpezar()
    },
    detener() {
      actual?.stop()
    },
    abortar() {
      const rec = actual
      if (!rec) return
      rec.onresult = null
      rec.onerror = null
      rec.onend = null
      actual = null
      rec.abort()
      avisos.alTerminar()
    },
  }
}
