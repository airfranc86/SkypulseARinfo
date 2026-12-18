import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

interface Cabecera {
  key: string
  value: string
}

const config = JSON.parse(readFileSync(new URL('../vercel.json', import.meta.url), 'utf8')) as {
  headers: { source: string; headers: Cabecera[] }[]
}

function politica(): string {
  const global = config.headers.find((bloque) => bloque.source === '/(.*)')
  const valor = global?.headers.find((cabecera) => cabecera.key === 'Permissions-Policy')?.value
  assert.ok(valor, 'the site sends a Permissions-Policy header')
  return valor
}

test('the site allows the microphone to itself only: Mora dictation needs it, no embedded frame gets it', () => {
  assert.match(politica(), /microphone=\(self\)/)
})

test('the camera and payments stay blocked, geolocation stays for the site itself', () => {
  const valor = politica()
  assert.match(valor, /camera=\(\)/)
  assert.match(valor, /payment=\(\)/)
  assert.match(valor, /geolocation=\(self\)/)
})
