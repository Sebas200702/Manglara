import type { AcademicFrameHandlers, AcademicStatus, ReadProgressState } from './academic-embed-types'
import { parseRead, parseReadAction } from './academic-embed-validation'

/** Control DOM autenticado por origen/ventana/instancia; nunca autoriza contexto. */
export const connectAcademicFrame = (parentOrigin: string, stop: () => void, showPanelLayout?: () => void, handlers: AcademicFrameHandlers = {}) => {
  let instance: string | undefined
  let panel = false
  let lastStatus: AcademicStatus | undefined
  const send = (type: string, payload: Record<string, unknown> = {}) => {
    if (instance && window.parent !== window) window.parent.postMessage({ type, version: 1, instance, ...payload }, parentOrigin)
  }
  const stopAndClose = () => { try { stop() } finally { send('academic:close') } }
  const listener = (event: MessageEvent<unknown>) => {
    const data = event.data
    if (event.origin !== parentOrigin || event.source !== window.parent || !data || typeof data !== 'object' || !('type' in data) || !('version' in data) || data.version !== 1 || !('instance' in data) || typeof data.instance !== 'string' || !/^[a-f0-9-]{36}$/.test(data.instance)) return
    const fields = data as Record<string, unknown>
    if (data.type === 'academic:hello') {
      instance = data.instance
      panel = fields.layout === 'lesson-panel'
      if (panel) showPanelLayout?.()
      handlers.setReadable?.(fields.readable === true)
      send('academic:ready')
      if (lastStatus) send('academic:status', { state: lastStatus })
    } else if (!instance || data.instance !== instance) {
      return
    } else if (data.type === 'academic:stop') {
      stopAndClose()
    } else if (data.type === 'academic:read') {
      const read = parseRead(fields)
      if (read) handlers.read?.(read.paragraphs, read.start)
    } else if (data.type === 'academic:read-control') {
      const action = parseReadAction(fields)
      if (action) handlers.readControl?.(action)
    }
  }
  window.addEventListener('message', listener)
  const escape = (event: KeyboardEvent) => {
    if (panel && instance && event.key === 'Escape' && !event.isComposing) {
      event.preventDefault()
      stopAndClose()
    }
  }
  window.addEventListener('keydown', escape)
  return {
    close: () => send('academic:close'),
    error: () => send('academic:error'),
    status: (state: AcademicStatus) => { if (state === lastStatus) return; lastStatus = state; send('academic:status', { state }) },
    readRequest: () => send('academic:read-request'),
    readProgress: (state: ReadProgressState, id: number | null, index: number, total: number) => send('academic:read-progress', { state, id, index, total }),
    dispose: () => { window.removeEventListener('message', listener); window.removeEventListener('keydown', escape) },
  }
}
