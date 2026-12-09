import { afterEach, expect, test } from 'bun:test'
import { VoiceClient } from '../../../lib/voice-client'
import { academicError, academicErrorAction } from '../academic-error'

class RecordingSocket {
  static readonly OPEN = 1
  static readonly CONNECTING = 0
  static readonly CLOSING = 2
  static readonly CLOSED = 3
  static last: RecordingSocket
  readyState = RecordingSocket.CONNECTING
  sent: string[] = []
  onopen: (() => void) | null = null
  onclose: (() => void) | null = null
  onerror: (() => void) | null = null
  onmessage: ((event: MessageEvent) => void) | null = null
  constructor() { RecordingSocket.last = this }
  send(data: string) { this.sent.push(data) }
  close() { this.readyState = RecordingSocket.CLOSED; this.onclose?.() }
  serverSends(message: unknown) { this.onmessage?.({ data: JSON.stringify(message) } as MessageEvent) }
}

const originals = { socket: globalThis.WebSocket, window: globalThis.window, audio: (globalThis as { AudioContext?: unknown }).AudioContext }
let audioContexts = 0
let micRequests = 0

const install = () => {
  globalThis.WebSocket = RecordingSocket as unknown as typeof WebSocket
  globalThis.window = { location: { protocol: 'http:' } } as Window & typeof globalThis
  ;(globalThis as { AudioContext?: unknown }).AudioContext = class { constructor() { audioContexts += 1 } }
  Object.defineProperty(globalThis, 'navigator', {
    configurable: true,
    value: { mediaDevices: { getUserMedia: async () => { micRequests += 1; throw new Error('no mic') } } },
  })
  audioContexts = 0
  micRequests = 0
}

afterEach(() => {
  globalThis.WebSocket = originals.socket
  globalThis.window = originals.window
  ;(globalThis as { AudioContext?: unknown }).AudioContext = originals.audio
})

test('typed question travels as text and the streamed answer arrives as text with no audio or microphone', async () => {
  install()
  const transcripts: Array<[string, string]> = []
  let completed = 0
  const client = new VoiceClient({
    onTranscript: (role, text) => transcripts.push([role, text]),
    onTurnComplete: () => { completed += 1 },
  }, 'ws://test/academic/ws/voice')
  const connecting = client.connect()
  const socket = RecordingSocket.last
  socket.readyState = RecordingSocket.OPEN
  socket.onopen?.()
  socket.serverSends({ type: 'session_ready' })
  await connecting

  expect(client.sendText('¿Qué es un manglar?')).toBe(true)
  expect(socket.sent.map((frame) => JSON.parse(frame))).toEqual([{ type: 'text', data: '¿Qué es un manglar?' }])
  socket.serverSends({ type: 'transcript', role: 'model', text: 'Es un ' })
  socket.serverSends({ type: 'transcript', role: 'model', text: 'bosque de marea.' })
  socket.serverSends({ type: 'turn_complete' })

  expect(transcripts).toEqual([['model', 'Es un '], ['model', 'bosque de marea.']])
  expect(completed).toBe(1)
  expect(audioContexts).toBe(0)
  expect(micRequests).toBe(0)
  client.disconnect()
})

test('text answer failures are non fatal and tell the learner in plain words', () => {
  expect(academicErrorAction('ACADEMIC_TEXT_FAILED')).toBe('text-failed')
  expect(academicErrorAction('ACADEMIC_TEXT_BLOCKED')).toBe('text-failed')
  expect(academicError('ACADEMIC_TEXT_FAILED')).toContain('No pude responder')
  expect(academicError('ACADEMIC_TEXT_BLOCKED')).toContain('revisión')
  expect(academicErrorAction('RESPONSE_BLOCKED')).toBe('fatal')
  expect(academicErrorAction('ACADEMIC_TURN_BUSY')).toBe('turn-busy')
})
