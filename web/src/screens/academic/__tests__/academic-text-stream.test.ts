import { afterEach, expect, test } from 'bun:test'
import { VoiceClient } from '../../../lib/voice-client'
import { appendMessage } from '../use-academic-tutor'
import type { AcademicMessage } from '../academic-types'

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

const originals = { socket: globalThis.WebSocket, window: globalThis.window }

afterEach(() => {
  globalThis.WebSocket = originals.socket
  globalThis.window = originals.window
})

const open = async (callbacks: ConstructorParameters<typeof VoiceClient>[0]) => {
  globalThis.WebSocket = RecordingSocket as unknown as typeof WebSocket
  globalThis.window = { location: { protocol: 'http:' } } as Window & typeof globalThis
  const client = new VoiceClient(callbacks, 'ws://test/academic/ws/voice')
  const connecting = client.connect()
  const socket = RecordingSocket.last
  socket.readyState = RecordingSocket.OPEN
  socket.onopen?.()
  socket.serverSends({ type: 'session_ready' })
  await connecting
  return { client, socket }
}

test('the thread grows on every streamed chunk, before turn_complete arrives', async () => {
  let thread: AcademicMessage[] = [{ role: 'user', text: '¿Qué es un manglar?' }]
  const snapshots: string[] = []
  let completedWith = ''
  const { client, socket } = await open({
    onTranscript: (role, text) => {
      thread = appendMessage(thread, role, text)
      snapshots.push(thread.at(-1)?.text ?? '')
    },
    onTurnComplete: () => { completedWith = thread.at(-1)?.text ?? '' },
  })
  socket.serverSends({ type: 'transcript', role: 'model', text: 'Es un ' })
  expect(snapshots).toEqual(['Es un '])
  expect(completedWith).toBe('')
  socket.serverSends({ type: 'transcript', role: 'model', text: 'bosque ' })
  socket.serverSends({ type: 'transcript', role: 'model', text: 'de marea.' })
  expect(snapshots).toEqual(['Es un ', 'Es un bosque ', 'Es un bosque de marea.'])
  expect(thread.map((message) => message.role)).toEqual(['user', 'model'])
  socket.serverSends({ type: 'turn_complete' })
  expect(completedWith).toBe('Es un bosque de marea.')
  client.disconnect()
})

test('appendMessage opens a new message on a role change and keeps the thread bounded', () => {
  expect(appendMessage([{ role: 'model', text: 'a' }], 'user', 'b')).toEqual([{ role: 'model', text: 'a' }, { role: 'user', text: 'b' }])
  const long = Array.from({ length: 120 }, (_, i) => ({ role: i % 2 ? 'model' : 'user', text: String(i) }))
  expect(appendMessage(long, 'user', 'x').length).toBeLessThanOrEqual(100)
  expect(appendMessage([{ role: 'model', text: 'a'.repeat(20000) }], 'model', 'bcd')[0].text.length).toBe(20000)
})

test('read request carries the next paragraph only when there is one', async () => {
  const { client, socket } = await open({})
  expect(client.sendRead('Uno', 'normal')).toBe(true)
  expect(client.sendRead('Dos', 'slow', 'Tres')).toBe(true)
  expect(socket.sent.map((frame) => JSON.parse(frame))).toEqual([
    { type: 'read', text: 'Uno', pace: 'normal' },
    { type: 'read', text: 'Dos', pace: 'slow', next: 'Tres' },
  ])
  client.disconnect()
})
