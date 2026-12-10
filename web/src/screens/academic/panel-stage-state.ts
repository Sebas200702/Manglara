import type { ReaderStatus } from './read-aloud-controller'

/** What the avatar stage of the docked panel is showing. */
export type StageMode = 'idle' | 'call' | 'reading'

export const stageMode = (callActive: boolean, reading: ReaderStatus): StageMode =>
  callActive ? 'call' : reading === 'reading' || reading === 'paused' || reading === 'asking' ? 'reading' : 'idle'

/** Primary button under the character: starts the voice call, becomes "Colgar" during it. */
export const callButtonLabel = (callActive: boolean): 'Llamar a Manglara' | 'Colgar' =>
  callActive ? 'Colgar' : 'Llamar a Manglara'

/** The character is created in the background as soon as a layout that shows it is decided. */
export const shouldLoadAvatar = (panelLayout: boolean, fullLayout: boolean): boolean => panelLayout || fullLayout

/** The avatar renders only while its stage is on screen and the page is visible (nothing runs off-screen). */
export const avatarShouldRender = (wanted: boolean, ready: boolean, intersecting: boolean, pageVisible: boolean): boolean =>
  wanted && ready && intersecting && pageVisible

/** Render rate: idle breathing in the small stage is cheap; speaking needs the full rate for lip-sync. */
export const stageFps = (mode: StageMode, panelLayout: boolean): number => (panelLayout && mode === 'idle' ? 15 : 30)

/** Pixel-ratio cap of the canvas: the docked stage is small, so a high-DPI ratio only costs fill rate. */
export const stagePixelRatio = (panelLayout: boolean): number | undefined => (panelLayout ? 1.5 : undefined)

interface CaptionInput {
  mode: StageMode
  connecting: boolean
  speaking: boolean
  muted: boolean
  avatarFailed: boolean
}

/** Short status line under the character. */
export const stageCaption = (input: CaptionInput): string => {
  if (input.mode === 'call') {
    if (input.muted) return 'Micrófono silenciado.'
    return input.speaking ? 'Hablando…' : 'Te escucho…'
  }
  if (input.mode === 'reading') return 'Leyendo en voz alta'
  if (input.connecting) return 'Conectando…'
  if (input.avatarFailed) return 'Puedes seguir por texto.'
  return 'Llámame o escríbeme.'
}

/** Camera distance of the docked stage: wide and short, so the lean-in gesture must not crop the hair. */
export const stageCameraDistance = (panelLayout: boolean): number | undefined => (panelLayout ? 1.8 : undefined)
