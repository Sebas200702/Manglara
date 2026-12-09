export type AcademicStatus = 'connecting' | 'ready' | 'responding' | 'speaking' | 'reading' | 'call'
export type ReadAction = 'pause' | 'resume' | 'stop' | 'prev' | 'next'
export type ReadProgressState = 'reading' | 'paused' | 'stopped' | 'done'

export interface ReadParagraph {
  id: number
  text: string
}

/** Reacciones a mensajes del aula ya autenticados por origen, ventana e instancia. */
export interface AcademicFrameHandlers {
  setReadable?: (readable: boolean) => void
  read?: (paragraphs: ReadParagraph[], start: number) => void
  readControl?: (action: ReadAction) => void
}

export const READ_ACTIONS: readonly string[] = ['pause', 'resume', 'stop', 'prev', 'next']
export const READ_MAX_ITEMS = 200
export const READ_MAX_TEXT = 1500
export const READ_MAX_TOTAL = 100000
