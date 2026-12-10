import { describe, expect, test } from 'bun:test'
import {
  avatarShouldRender,
  callButtonLabel,
  shouldLoadAvatar,
  stageCaption,
  stageFps,
  stageMode,
  stageCameraDistance,
  stagePixelRatio,
} from '../panel-stage-state'

const base = { mode: 'idle', connecting: false, speaking: false, muted: false, avatarFailed: false } as const

describe('stage mode', () => {
  test('call wins over reading, reading over idle', () => {
    expect(stageMode(false, 'idle')).toBe('idle')
    expect(stageMode(false, 'reading')).toBe('reading')
    expect(stageMode(false, 'paused')).toBe('reading')
    expect(stageMode(false, 'done')).toBe('idle')
    expect(stageMode(true, 'reading')).toBe('call')
  })
})

describe('call button', () => {
  test('starts the call, then hangs up', () => {
    expect(callButtonLabel(false)).toBe('Llamar a Manglara')
    expect(callButtonLabel(true)).toBe('Colgar')
  })
})

describe('avatar loading and rendering', () => {
  test('loads in the background once any layout is decided, not before', () => {
    expect(shouldLoadAvatar(false, false)).toBe(false)
    expect(shouldLoadAvatar(true, false)).toBe(true)
    expect(shouldLoadAvatar(false, true)).toBe(true)
  })
  test('renders only while ready, on screen and the page is visible', () => {
    expect(avatarShouldRender(true, true, true, true)).toBe(true)
    expect(avatarShouldRender(true, false, true, true)).toBe(false)
    expect(avatarShouldRender(true, true, false, true)).toBe(false)
    expect(avatarShouldRender(true, true, true, false)).toBe(false)
    expect(avatarShouldRender(false, true, true, true)).toBe(false)
  })
  test('small stage idles at a lower rate and ratio; full screen keeps the defaults', () => {
    expect(stageFps('idle', true)).toBe(15)
    expect(stageFps('reading', true)).toBe(30)
    expect(stageFps('call', true)).toBe(30)
    expect(stageFps('idle', false)).toBe(30)
    expect(stagePixelRatio(true)).toBe(1.5)
    expect(stagePixelRatio(false)).toBeUndefined()
    expect(stageCameraDistance(true)).toBe(1.8)
    expect(stageCameraDistance(false)).toBeUndefined()
  })
})

describe('stage caption', () => {
  test('idle, connecting and failed avatar', () => {
    expect(stageCaption(base)).toBe('Llámame o escríbeme.')
    expect(stageCaption({ ...base, connecting: true })).toBe('Conectando…')
    expect(stageCaption({ ...base, avatarFailed: true })).toBe('Puedes seguir por texto.')
  })
  test('call shows muted, speaking or listening', () => {
    expect(stageCaption({ ...base, mode: 'call', muted: true })).toBe('Micrófono silenciado.')
    expect(stageCaption({ ...base, mode: 'call' })).toBe('Te escucho…')
    expect(stageCaption({ ...base, mode: 'call', speaking: true })).toBe('Hablando…')
  })
  test('reading says so (progress lives in the player)', () => {
    expect(stageCaption({ ...base, mode: 'reading' })).toBe('Leyendo en voz alta')
  })
})
