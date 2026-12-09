import { afterEach, expect, test } from 'bun:test'
import { connectAcademicFrame } from '../academic-embed'
import type { ReadAction, ReadParagraph } from '../academic-embed-types'

const originalWindow = globalThis.window
afterEach(() => { globalThis.window = originalWindow })

const origin = 'https://aula.academia.localhost:8443'
const instance = '123e4567-e89b-42d3-a456-426614174000'

const setup = () => {
  const sent: { value: Record<string, unknown>; origin: string }[] = []
  const parent = { postMessage: (value: Record<string, unknown>, to: string) => sent.push({ value, origin: to }) }
  const mock = Object.assign(new EventTarget(), { parent })
  globalThis.window = mock as unknown as Window & typeof globalThis
  const calls = { readable: [] as boolean[], reads: [] as { paragraphs: ReadParagraph[]; start: number }[], controls: [] as ReadAction[] }
  const bridge = connectAcademicFrame(origin, () => {}, undefined, {
    setReadable: (value) => calls.readable.push(value),
    read: (paragraphs, start) => calls.reads.push({ paragraphs, start }),
    readControl: (action) => calls.controls.push(action),
  })
  const emit = (data: Record<string, unknown>, from = origin, source: unknown = parent) => {
    const event = new Event('message')
    Object.defineProperties(event, { origin: { value: from }, source: { value: source }, data: { value: { version: 1, instance, ...data } } })
    mock.dispatchEvent(event)
  }
  return { sent, parent, bridge, calls, emit }
}
const para = (id: number, text = 'Texto.') => ({ id, text })

test('hello reports readable only when it is exactly true', () => {
  const { emit, calls } = setup()
  emit({ type: 'academic:hello', layout: 'lesson-panel', readable: true })
  emit({ type: 'academic:hello', layout: 'lesson-panel', readable: 'yes' })
  emit({ type: 'academic:hello', layout: 'lesson-panel' })
  expect(calls.readable).toEqual([true, false, false])
})

test('valid read and read-control reach the handlers after hello', () => {
  const { emit, calls } = setup()
  emit({ type: 'academic:hello' })
  emit({ type: 'academic:read', paragraphs: [para(7), para(9)], start: 1, extra: 'ignored' })
  for (const action of ['pause', 'resume', 'stop', 'prev', 'next']) emit({ type: 'academic:read-control', action })
  expect(calls.reads).toEqual([{ paragraphs: [para(7), para(9)], start: 1 }])
  expect(calls.controls).toEqual(['pause', 'resume', 'stop', 'prev', 'next'])
})

test('invalid read payloads are dropped', () => {
  const { emit, calls } = setup()
  emit({ type: 'academic:hello' })
  const big = (n: number) => Array.from({ length: n }, (_, i) => para(i))
  const bad: Record<string, unknown>[] = [
    { paragraphs: [], start: 0 }, { paragraphs: big(201), start: 0 }, { paragraphs: 'x', start: 0 },
    { paragraphs: [para(1)], start: 1 }, { paragraphs: [para(1)], start: -1 }, { paragraphs: [para(1)], start: 0.5 },
    { paragraphs: [para(1, '')], start: 0 }, { paragraphs: [para(1, 'a'.repeat(1501))], start: 0 },
    { paragraphs: [{ id: '1', text: 'x' }], start: 0 }, { paragraphs: [{ id: 1, text: 5 }], start: 0 },
    { paragraphs: [null], start: 0 }, { paragraphs: Array.from({ length: 70 }, (_, i) => para(i, 'a'.repeat(1500))), start: 0 },
    { start: 0 },
  ]
  for (const payload of bad) emit({ type: 'academic:read', ...payload })
  expect(calls.reads).toEqual([])
  expect(big(200).length).toBe(200)
  emit({ type: 'academic:read', paragraphs: big(200), start: 199 })
  expect(calls.reads.length).toBe(1)
})

test('invalid read-control actions are dropped', () => {
  const { emit, calls } = setup()
  emit({ type: 'academic:hello' })
  for (const action of ['play', '', 5, null, undefined, 'PAUSE']) emit({ type: 'academic:read-control', action })
  emit({ type: 'academic:read-control' })
  expect(calls.controls).toEqual([])
})

test('read messages need parent origin, window, hello and the current instance', () => {
  const { emit, calls, parent } = setup()
  const read = { type: 'academic:read', paragraphs: [para(1)], start: 0 }
  emit(read)
  emit({ type: 'academic:read-control', action: 'pause' })
  expect(calls.reads.length + calls.controls.length).toBe(0)
  emit({ type: 'academic:hello' })
  emit(read, 'https://untrusted.invalid')
  emit(read, origin, {})
  emit({ ...read, instance: 'obsolete' })
  emit({ ...read, version: 2 })
  expect(calls.reads.length).toBe(0)
  emit(read, origin, parent)
  expect(calls.reads.length).toBe(1)
})

test('outbound messages are sent only after hello and status is replayed on hello', () => {
  const { emit, sent, bridge } = setup()
  bridge.status('connecting')
  bridge.readRequest()
  bridge.readProgress('reading', 1, 0, 3)
  expect(sent).toEqual([])
  emit({ type: 'academic:hello' })
  expect(sent.map((item) => item.value)).toEqual([
    { type: 'academic:ready', version: 1, instance },
    { type: 'academic:status', version: 1, instance, state: 'connecting' },
  ])
  bridge.status('connecting')
  bridge.status('speaking')
  bridge.readRequest()
  bridge.readProgress('paused', null, 2, 5)
  expect(sent.slice(2).map((item) => item.value)).toEqual([
    { type: 'academic:status', version: 1, instance, state: 'speaking' },
    { type: 'academic:read-request', version: 1, instance },
    { type: 'academic:read-progress', version: 1, instance, state: 'paused', id: null, index: 2, total: 5 },
  ])
  expect(sent.every((item) => item.origin === origin)).toBe(true)
})
