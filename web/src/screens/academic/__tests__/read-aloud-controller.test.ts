import { expect, test } from 'bun:test'
import { ReadAloudController, SETTLE_MS, type ReadPace, type ReadSnapshot } from '../read-aloud-controller'

const paragraphs = [1, 2, 3].map((id) => ({ id: id * 10, text: `Párrafo ${id}.` }))

const make = (accept = true) => {
  const log = { spoken: [] as { text: string; pace: ReadPace }[], progress: [] as unknown[][], silence: [] as boolean[], questions: 0, snaps: [] as ReadSnapshot[] }
  let timer: (() => void) | undefined
  const reader = new ReadAloudController({
    speak: (text, pace) => { log.spoken.push({ text, pace }); return accept },
    progress: (...args) => log.progress.push(args),
    silence: (on) => log.silence.push(on),
    sendQuestion: () => { log.questions++ },
    changed: (snap) => log.snaps.push(snap),
    after: (_ms, run) => { timer = run; return () => { if (timer === run) timer = undefined } },
  })
  /** Termina el turno actual: generación completa y avatar en silencio. */
  const finish = () => { reader.turnComplete(); const run = timer; timer = undefined; run?.() }
  const fire = () => { const run = timer; timer = undefined; run?.() }
  return { reader, log, finish, fire, hasTimer: () => timer !== undefined }
}
const last = (log: { progress: unknown[][] }) => log.progress.at(-1)

test('reads paragraphs one at a time, advancing on completion, then done', () => {
  const { reader, log, finish } = make()
  reader.load(paragraphs, 0)
  expect(log.spoken.map((s) => s.text)).toEqual(['Párrafo 1.'])
  expect(last(log)).toEqual(['reading', 10, 0, 3])
  finish()
  finish()
  expect(log.spoken.map((s) => s.text)).toEqual(['Párrafo 1.', 'Párrafo 2.', 'Párrafo 3.'])
  finish()
  expect(last(log)).toEqual(['done', 30, 2, 3])
  expect(reader.snapshot.status).toBe('done')
})

test('start index and pace are honored', () => {
  const { reader, log } = make()
  reader.setPace('slow')
  reader.load(paragraphs, 2)
  expect(log.spoken).toEqual([{ text: 'Párrafo 3.', pace: 'slow' }])
})

test('does not advance while the avatar is still speaking', () => {
  const { reader, log, hasTimer } = make()
  reader.load(paragraphs, 0)
  reader.speaking(true)
  reader.turnComplete()
  expect(hasTimer()).toBe(false)
  expect(log.spoken.length).toBe(1)
  reader.speaking(false)
  expect(hasTimer()).toBe(true)
  expect(SETTLE_MS).toBeGreaterThan(0)
})

test('pause flushes the audible paragraph at once and resume re-sends the same paragraph', () => {
  const { reader, log, finish } = make()
  reader.load(paragraphs, 0)
  reader.pause()
  expect(log.silence.at(-1)).toBe(true)
  expect(last(log)).toEqual(['paused', 10, 0, 3])
  expect(reader.snapshot.status).toBe('paused')
  finish()
  expect(log.spoken.length).toBe(1)
  expect(last(log)).toEqual(['paused', 10, 0, 3])
  reader.resume()
  expect(log.spoken.map((s) => s.text)).toEqual(['Párrafo 1.', 'Párrafo 1.'])
  expect(last(log)).toEqual(['reading', 10, 0, 3])
})

test('resume before the abandoned paragraph finished re-sends it once that turn ends', () => {
  const { reader, log, finish } = make()
  reader.load(paragraphs, 1)
  reader.pause()
  reader.resume()
  expect(log.spoken.length).toBe(1)
  finish()
  expect(log.spoken.map((s) => s.text)).toEqual(['Párrafo 2.', 'Párrafo 2.'])
})

test('prev and next move the paragraph and silence the one in flight', () => {
  const { reader, log, finish } = make()
  reader.load(paragraphs, 1)
  reader.step(1)
  expect(reader.snapshot.index).toBe(2)
  expect(log.silence.at(-1)).toBe(true)
  expect(log.spoken.length).toBe(1)
  finish()
  expect(log.spoken.at(-1)?.text).toBe('Párrafo 3.')
  expect(log.silence.at(-1)).toBe(false)
  reader.step(1)
  expect(reader.snapshot.index).toBe(2)
  reader.step(-1)
  reader.step(-1)
  reader.step(-1)
  expect(reader.snapshot.index).toBe(0)
})

test('stop silences, reports stopped and ignores the rest of the turn', () => {
  const { reader, log, finish } = make()
  reader.load(paragraphs, 0)
  reader.stop()
  expect(last(log)).toEqual(['stopped', 10, 0, 3])
  finish()
  expect(log.spoken.length).toBe(1)
  expect(reader.snapshot.status).toBe('idle')
})

test('a spoken question pauses and resumes at the same paragraph after the answer', () => {
  const { reader, log, finish } = make()
  reader.load(paragraphs, 1)
  reader.voiceQuestion()
  expect(reader.snapshot.status).toBe('asking')
  expect(last(log)).toEqual(['paused', 20, 1, 3])
  reader.turnComplete() // resto del turno abandonado: se ignora
  expect(log.spoken.length).toBe(1)
  reader.modelActivity()
  finish()
  expect(log.spoken.map((s) => s.text)).toEqual(['Párrafo 2.', 'Párrafo 2.'])
  expect(reader.snapshot.status).toBe('reading')
})

test('a typed question while reading is queued until the paragraph closes, then the answer resumes the same paragraph', () => {
  const { reader, log, finish } = make()
  reader.load(paragraphs, 0)
  expect(reader.beforeQuestion()).toBe(false)
  expect(reader.hasQueuedQuestion).toBe(true)
  expect(log.silence.at(-1)).toBe(true)
  finish()
  expect(log.questions).toBe(1)
  expect(log.spoken.length).toBe(1)
  reader.modelActivity()
  finish()
  expect(log.spoken.map((s) => s.text)).toEqual(['Párrafo 1.', 'Párrafo 1.'])
})

test('a question while paused does not restart the reading', () => {
  const { reader, log, finish } = make()
  reader.load(paragraphs, 0)
  reader.pause()
  finish()
  expect(reader.beforeQuestion()).toBe(true)
  reader.modelActivity()
  finish()
  expect(reader.snapshot.status).toBe('paused')
  expect(log.spoken.length).toBe(1)
})

test('an unavailable synthesis stops reading instead of skipping valid paragraphs', () => {
  const { reader, log } = make()
  reader.load(paragraphs, 0)
  reader.unavailable()
  expect(log.spoken.map((s) => s.text)).toEqual(['Párrafo 1.'])
  expect(reader.snapshot.status).toBe('idle')
  expect(last(log)).toEqual(['stopped', 10, 0, 3])
})

test('a rejected fragment is skipped without audio', () => {
  const { reader, log, fire } = make()
  reader.load(paragraphs, 0)
  reader.rejected()
  fire()
  expect(log.spoken.map((s) => s.text)).toEqual(['Párrafo 1.', 'Párrafo 2.'])
})

test('rejected fragments are skipped one by one and reported as progress', () => {
  const { reader, log, fire } = make()
  reader.load(paragraphs, 0)
  reader.rejected()
  fire()
  expect(last(log)).toEqual(['reading', 20, 1, 3])
  reader.turnComplete()
  fire()
  expect(log.spoken.map((s) => s.text)).toEqual(['Párrafo 1.', 'Párrafo 2.', 'Párrafo 3.'])
  expect(reader.snapshot.status).toBe('reading')
})

test('when every paragraph is rejected reading stops with a notice and the session stays usable', () => {
  const calls: string[] = []
  const log = { progress: [] as unknown[][] }
  const reader = new ReadAloudController({
    speak: () => true,
    progress: (...args) => log.progress.push(args),
    silence: () => {},
    sendQuestion: () => {},
    changed: () => {},
    unreadable: () => calls.push('unreadable'),
    after: (_ms, run) => { queueMicrotask(() => {}); pending = run; return () => { if (pending === run) pending = undefined } },
  })
  let pending: (() => void) | undefined
  reader.load(paragraphs, 0)
  for (let i = 0; i < 3 && reader.snapshot.status === 'reading'; i++) { reader.rejected(); const run = pending; pending = undefined; run?.() }
  expect(calls).toEqual(['unreadable'])
  expect(reader.snapshot.status).toBe('idle')
  expect(log.progress.at(-1)).toEqual(['stopped', 30, 2, 3])
  reader.load(paragraphs, 0)
  expect(reader.snapshot.status).toBe('reading')
})

test('a new load while an answer is in flight waits for it, and reset clears everything', () => {
  const { reader, log, finish } = make()
  reader.beforeQuestion()
  reader.modelActivity()
  reader.load(paragraphs, 0)
  expect(log.spoken.length).toBe(0)
  finish()
  expect(log.spoken.map((s) => s.text)).toEqual(['Párrafo 1.'])
  reader.reset()
  expect(last(log)).toEqual(['stopped', 10, 0, 3])
  expect(reader.snapshot.status).toBe('idle')
})

test('speak failure leaves the reader paused', () => {
  const { reader, log } = make(false)
  reader.load(paragraphs, 0)
  expect(reader.snapshot.status).toBe('paused')
  expect(last(log)).toEqual(['paused', 10, 0, 3])
})
