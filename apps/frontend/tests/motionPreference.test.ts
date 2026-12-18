import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  DESKTOP_MEDIA_QUERY,
  shouldShowThreads,
} from '../src/lib/motionPreference.ts'

test('shouldShowThreads: solo en escritorio y sin reducir el movimiento', () => {
  assert.equal(shouldShowThreads({ reducedMotion: false, isDesktop: true }), true)
  assert.equal(shouldShowThreads({ reducedMotion: false, isDesktop: false }), false)
  assert.equal(shouldShowThreads({ reducedMotion: true, isDesktop: true }), false)
  assert.equal(shouldShowThreads({ reducedMotion: true, isDesktop: false }), false)
})

test('DESKTOP_MEDIA_QUERY: 1024 px, como dice el comentario de Threads', () => {
  assert.equal(DESKTOP_MEDIA_QUERY, '(min-width: 1024px)')
})
