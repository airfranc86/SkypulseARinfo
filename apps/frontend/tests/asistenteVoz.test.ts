import { test } from 'node:test'
import assert from 'node:assert/strict'
import { MAX_PREGUNTA } from '../src/lib/asistente/cliente.ts'
import { crearDictado, constructorDeVoz, unirTexto, type ReconocimientoVoz } from '../src/lib/asistente/voz.ts'
import { textoDeErrorDeVoz } from '../src/lib/asistente/copy.ts'

// Dictation (speak to Mora instead of typing): the pure part. The browser's speech service is faked; the hook and the
// button are only wiring around these functions.

class Falso implements ReconocimientoVoz {
  static ultimo: Falso | null = null
  static creados = 0
  lang = ''
  continuous = true
  interimResults = true
  maxAlternatives = 0
  onresult: ((e: any) => void) | null = null
  onerror: ((e: { error: string }) => void) | null = null
  onend: (() => void) | null = null
  llamadas: string[] = []
  constructor() {
    Falso.ultimo = this
    Falso.creados += 1
  }
  start() { this.llamadas.push('start') }
  stop() { this.llamadas.push('stop') }
  abort() { this.llamadas.push('abort') }
}

function resultado(...partes: Array<{ texto: string; final: boolean }>) {
  const results = partes.map((p) => Object.assign([{ transcript: p.texto }], { isFinal: p.final }))
  return { resultIndex: 0, results }
}

function armar() {
  const eventos: string[] = []
  const dictado = crearDictado(Falso, {
    alEmpezar: () => eventos.push('empezar'),
    alTexto: (t) => eventos.push(`texto:${t}`),
    alError: (m) => eventos.push(`error:${m}`),
    alTerminar: () => eventos.push('terminar'),
  })
  return { dictado, eventos }
}

// ── Which browsers can do it ────────────────────────────────────────────────

test('the speech constructor is the standard one, or the webkit one, or none', () => {
  class Estandar {}
  class Webkit {}
  assert.equal(constructorDeVoz({ SpeechRecognition: Estandar as never, webkitSpeechRecognition: Webkit as never }), Estandar)
  assert.equal(constructorDeVoz({ webkitSpeechRecognition: Webkit as never }), Webkit)
  assert.equal(constructorDeVoz({}), null)
  assert.equal(constructorDeVoz(undefined), null)
})

// ── What goes into the field ────────────────────────────────────────────────

test('dictated text is added after what is already written, with one space', () => {
  assert.equal(unirTexto('', 'va a llover hoy'), 'va a llover hoy')
  assert.equal(unirTexto('¿Cómo está', 'el finde?'), '¿Cómo está el finde?')
  assert.equal(unirTexto('Hola  ', '  mañana  '), 'Hola mañana')
})

test('an empty dictation leaves the text as it was', () => {
  assert.equal(unirTexto('algo', '   '), 'algo')
  assert.equal(unirTexto('', ''), '')
})

test('the result never goes over the question limit (counted in code points, as the backend does)', () => {
  const largo = unirTexto('a'.repeat(MAX_PREGUNTA - 3), ' 😀😀😀😀😀')
  assert.equal(Array.from(largo).length, MAX_PREGUNTA)
})

// ── The session ─────────────────────────────────────────────────────────────

test('it listens in Argentine Spanish, once per press, final results only', () => {
  Falso.creados = 0
  const { dictado, eventos } = armar()
  dictado.iniciar()
  const rec = Falso.ultimo!
  assert.equal(rec.lang, 'es-AR')
  assert.equal(rec.continuous, false)
  assert.equal(rec.interimResults, false)
  assert.deepEqual(rec.llamadas, ['start'])
  assert.deepEqual(eventos, ['empezar'])
  dictado.iniciar() // a second press while listening does not open a second session
  assert.equal(Falso.creados, 1)
})

test('a final result becomes text; an interim one is ignored', () => {
  const { dictado, eventos } = armar()
  dictado.iniciar()
  Falso.ultimo!.onresult!(resultado({ texto: 'va a ll', final: false }))
  assert.deepEqual(eventos, ['empezar'])
  Falso.ultimo!.onresult!(resultado({ texto: '¿va a llover hoy?', final: true }))
  assert.deepEqual(eventos, ['empezar', 'texto:¿va a llover hoy?'])
})

test('several final parts are joined with a space', () => {
  const { dictado, eventos } = armar()
  dictado.iniciar()
  Falso.ultimo!.onresult!(resultado({ texto: 'hace calor', final: true }, { texto: 'en Córdoba', final: true }))
  assert.equal(eventos.at(-1), 'texto:hace calor en Córdoba')
})

test('when the browser ends the session it says so, and a new press starts a new session', () => {
  Falso.creados = 0
  const { dictado, eventos } = armar()
  dictado.iniciar()
  Falso.ultimo!.onend!()
  assert.equal(eventos.at(-1), 'terminar')
  dictado.iniciar()
  assert.equal(Falso.creados, 2)
})

test('an error is reported as a sentence, never as a code', () => {
  const { dictado, eventos } = armar()
  dictado.iniciar()
  Falso.ultimo!.onerror!({ error: 'not-allowed' })
  const error = eventos.find((e) => e.startsWith('error:'))!
  assert.doesNotMatch(error, /not-allowed/)
  assert.match(error, /micr[óo]fono/i)
})

test('an error ends the session at once, so the panel stops saying it is listening', () => {
  Falso.creados = 0
  const { dictado, eventos } = armar()
  dictado.iniciar()
  Falso.ultimo!.onerror!({ error: 'not-allowed' })
  assert.deepEqual(eventos.map((e) => e.split(':')[0]), ['empezar', 'error', 'terminar'])
  dictado.iniciar() // the next press is a new session, even if the browser never sent `end`
  assert.equal(Falso.creados, 2)
})

test('the late `end` of a session that already failed does not end the next one', () => {
  Falso.creados = 0
  const { dictado, eventos } = armar()
  dictado.iniciar()
  const fallida = Falso.ultimo!
  fallida.onerror!({ error: 'network' })
  dictado.iniciar()
  eventos.length = 0
  fallida.onend!()
  assert.deepEqual(eventos, [])
  dictado.iniciar() // the new session is still the running one: no third session
  assert.equal(Falso.creados, 2)
})

test('stopping asks the browser to finish (so what was said is still delivered); aborting throws it away', () => {
  const a = armar()
  a.dictado.iniciar()
  a.dictado.detener()
  assert.deepEqual(Falso.ultimo!.llamadas, ['start', 'stop'])
  const b = armar()
  b.dictado.iniciar()
  b.dictado.abortar()
  assert.deepEqual(Falso.ultimo!.llamadas, ['start', 'abort'])
})

test('stopping or aborting with nothing running does nothing', () => {
  const { dictado, eventos } = armar()
  dictado.detener()
  dictado.abortar()
  assert.deepEqual(eventos, [])
})

// ── The sentences of the errors ─────────────────────────────────────────────

test('every speech error gets a plain sentence that offers a way forward, except the one the person caused', () => {
  for (const codigo of ['not-allowed', 'service-not-allowed', 'no-speech', 'audio-capture', 'network', 'language-not-supported', 'ocupado', 'raro']) {
    const texto = textoDeErrorDeVoz(codigo)
    assert.ok(texto && texto.length > 10, codigo)
    assert.doesNotMatch(texto, /not-allowed|no-speech|audio-capture|network|undefined|null/, codigo)
    assert.match(texto, /escrib/i, `${codigo} must offer to write the question`)
  }
  assert.equal(textoDeErrorDeVoz('aborted'), null)
})

// ── start() can throw ───────────────────────────────────────────────────────

test('if the browser is busy with a previous session, the person is told so and a new press can try again', () => {
  class Ocupado extends Falso {
    start() { throw Object.assign(new Error('busy'), { name: 'InvalidStateError' }) }
  }
  const eventos: string[] = []
  const dictado = crearDictado(Ocupado, {
    alEmpezar: () => eventos.push('empezar'),
    alTexto: (t) => eventos.push(`texto:${t}`),
    alError: (m) => eventos.push(`error:${m}`),
    alTerminar: () => eventos.push('terminar'),
  })
  dictado.iniciar()
  assert.equal(eventos.length, 1)
  assert.match(eventos[0], /ocupada/)
  assert.doesNotMatch(eventos[0], /InvalidStateError/)
  const antes = Falso.creados
  dictado.iniciar()
  assert.equal(Falso.creados, antes + 1, 'nothing stayed "listening": the second press tries again')
})

test('any other failure of start() gets the generic sentence, still without a code', () => {
  class Roto extends Falso {
    start() { throw new Error('raro') }
  }
  const eventos: string[] = []
  crearDictado(Roto, { alEmpezar() {}, alTexto() {}, alError: (m) => eventos.push(String(m)), alTerminar() {} }).iniciar()
  assert.match(eventos[0], /escrib/i)
  assert.doesNotMatch(eventos[0], /raro/)
})
