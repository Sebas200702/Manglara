import type { ReadParagraph, ReadProgressState } from './academic-embed-types'

export type ReadPace = 'slow' | 'normal' | 'fast'
export type ReaderStatus = 'idle' | 'reading' | 'paused' | 'asking' | 'done'

export interface ReadSnapshot {
  status: ReaderStatus
  index: number
  total: number
  id: number | null
  pace: ReadPace
}

export interface ReaderDeps {
  /** Envía un párrafo al modelo; false si no hay sesión. */
  speak: (text: string, pace: ReadPace, next?: string) => boolean
  progress: (state: ReadProgressState, id: number | null, index: number, total: number) => void
  /** Descarta audio y transcripción de un turno de lectura abandonado. */
  silence: (on: boolean) => void
  /** Un turno de lectura terminó y hay una pregunta escrita en espera. */
  sendQuestion: () => void
  changed: (snapshot: ReadSnapshot) => void
  /** Ningún párrafo pudo leerse: el servidor los rechazó todos. */
  unreadable?: () => void
  after: (ms: number, run: () => void) => () => void
}

/** Pausa tras terminar el turno de generación, para ver si la reproducción ya empezó (la voz ya no depende del avatar). */
export const SETTLE_MS = 150

type Turn = 'none' | 'read' | 'answer'

/** Máquina de estados de la lectura: un párrafo por turno, preguntas pausan y retoman en el mismo párrafo. */
export class ReadAloudController {
  private paragraphs: ReadParagraph[] = []
  private index = 0
  private status: ReaderStatus = 'idle'
  private pace: ReadPace = 'normal'
  private turn: Turn = 'none'
  private generated = false
  private talking = false
  private answerStarted = false
  private skip = false
  private queuedQuestion = false
  private rejections = 0
  private cancelTimer: (() => void) | undefined

  constructor(private readonly deps: ReaderDeps) {}

  get snapshot(): ReadSnapshot {
    return { status: this.status, index: this.index, total: this.paragraphs.length, id: this.paragraphs[this.index]?.id ?? null, pace: this.pace }
  }
  get active() { return this.status === 'reading' || this.status === 'asking' || this.status === 'paused' }
  get readTurn() { return this.turn === 'read' }
  get hasQueuedQuestion() { return this.queuedQuestion }

  load(paragraphs: ReadParagraph[], start: number) {
    if (paragraphs.length === 0) return
    this.paragraphs = paragraphs
    this.index = Math.min(Math.max(start, 0), paragraphs.length - 1)
    this.status = 'reading'
    this.queuedQuestion = false
    this.rejections = 0
    this.begin()
  }

  pause() {
    if (this.status !== 'reading' && this.status !== 'asking') return
    this.status = 'paused'
    // Audible playback stops now; the abandoned paragraph is re-sent on resume.
    if (this.turn === 'read') this.abandon()
    this.publish('paused')
  }

  resume() {
    if (this.status !== 'paused' && this.status !== 'asking') return
    this.status = 'reading'
    this.begin()
  }

  stop() {
    if (this.status === 'idle') return
    this.cancel()
    if (this.turn === 'read') this.abandon()
    this.status = 'idle'
    this.queuedQuestion = false
    this.publish('stopped')
  }

  /** Cierre de sesión: no queda ningún turno vivo. */
  reset() {
    const wasActive = this.status !== 'idle'
    this.cancel()
    this.turn = 'none'
    this.generated = this.talking = this.skip = this.queuedQuestion = this.answerStarted = false
    this.status = 'idle'
    this.deps.silence(false)
    if (wasActive) this.publish('stopped')
    else this.deps.changed(this.snapshot)
  }

  step(delta: -1 | 1) {
    if (this.status === 'idle' || this.paragraphs.length === 0) return
    const target = Math.min(Math.max(this.index + delta, 0), this.paragraphs.length - 1)
    if (target === this.index) return
    this.index = target
    if (this.status === 'done') this.status = 'paused'
    if (this.turn === 'read') this.abandon()
    if (this.status === 'reading') this.begin()
    else this.publish('paused')
  }

  setPace(pace: ReadPace) {
    this.pace = pace
    this.deps.changed(this.snapshot)
  }

  /** Antes de enviar una pregunta escrita. true: enviarla ya; false: se enviará al cerrar el párrafo en curso. */
  beforeQuestion(): boolean {
    if (this.turn === 'read') {
      this.abandon()
      this.queuedQuestion = true
      if (this.status === 'reading') this.status = 'asking'
      this.publish('paused')
      return false
    }
    this.startAnswer()
    return true
  }

  /** El alumno habló (transcripción de usuario) o interrumpió al modelo. */
  voiceQuestion() {
    if (this.turn === 'answer') return
    this.startAnswer()
  }

  /** El modelo empezó a responder: ya no es un turno de lectura abandonado. */
  modelActivity() {
    if (this.turn === 'answer') this.answerStarted = true
  }

  turnComplete() {
    if (this.turn === 'none' || (this.turn === 'answer' && !this.answerStarted)) return
    if (this.turn === 'read') this.rejections = 0
    this.generated = true
    this.check()
  }

  /** El servidor rechazó el fragmento (ACADEMIC_READ_INVALID): se salta sin audio. */
  rejected() {
    if (this.turn !== 'read') return
    this.rejections += 1
    if (this.rejections >= this.paragraphs.length && this.status === 'reading') {
      // Todo el texto fue rechazado: no hay nada que leer; la sesión sigue abierta.
      this.cancel()
      this.turn = 'none'
      this.generated = this.skip = false
      this.status = 'idle'
      this.rejections = 0
      this.publish('stopped')
      this.deps.unreadable?.()
      return
    }
    this.generated = true
    this.check()
  }

  /** La síntesis falló (ACADEMIC_READ_UNAVAILABLE): el fragmento era válido, así que no se salta; la lectura se detiene. */
  unavailable() {
    if (this.turn !== 'read') return
    this.cancel()
    this.turn = 'none'
    this.generated = this.skip = false
    this.rejections = 0
    this.deps.silence(false)
    if (this.status !== 'idle') {
      this.status = 'idle'
      this.queuedQuestion = false
      this.publish('stopped')
    }
    this.deps.unreadable?.()
  }

  speaking(on: boolean) {
    this.talking = on
    if (on) this.cancel()
    else this.check()
  }

  private startAnswer() {
    if (this.status === 'reading') this.status = 'asking'
    this.turn = 'answer'
    this.answerStarted = false
    this.generated = false
    this.skip = false
    this.deps.silence(false)
    if (this.active) this.publish('paused')
    else this.deps.changed(this.snapshot)
  }

  private begin() {
    if (this.turn === 'answer' && !this.answerStarted && !this.queuedQuestion) this.turn = 'none'
    if (this.turn === 'none') return this.speakCurrent()
    if (this.turn === 'read') this.abandon()
    this.publish('reading')
  }

  private speakCurrent() {
    this.turn = 'read'
    this.generated = false
    this.skip = false
    this.deps.silence(false)
    if (!this.deps.speak(this.paragraphs[this.index].text, this.pace, this.paragraphs[this.index + 1]?.text)) {
      this.turn = 'none'
      this.status = 'paused'
      return this.publish('paused')
    }
    this.publish('reading')
  }

  private abandon() {
    this.skip = true
    this.deps.silence(true)
  }

  private check() {
    if (this.turn === 'none' || !this.generated || this.talking) return
    this.cancel()
    this.cancelTimer = this.deps.after(SETTLE_MS, () => {
      this.cancelTimer = undefined
      if (!this.talking && this.generated && this.turn !== 'none') this.settle()
    })
  }

  private settle() {
    const was = this.turn
    const skipped = this.skip
    this.turn = 'none'
    this.generated = this.skip = false
    this.deps.silence(false)
    if (was === 'read') {
      if (this.queuedQuestion) {
        this.queuedQuestion = false
        this.turn = 'answer'
        this.answerStarted = false
        return this.deps.sendQuestion()
      }
      if (this.status === 'reading') return skipped ? this.speakCurrent() : this.advance(true)
      if (this.status === 'paused') return skipped ? this.publish('paused') : this.advance(false)
      return
    }
    if (this.status === 'asking' || this.status === 'reading') {
      this.status = 'reading'
      this.speakCurrent()
    }
  }

  private advance(speak: boolean) {
    if (this.index + 1 < this.paragraphs.length) {
      this.index += 1
      return speak ? this.speakCurrent() : this.publish('paused')
    }
    this.status = 'done'
    this.publish('done')
  }

  private cancel() {
    this.cancelTimer?.()
    this.cancelTimer = undefined
  }

  private publish(state: ReadProgressState) {
    this.deps.progress(state, this.paragraphs[this.index]?.id ?? null, this.index, this.paragraphs.length)
    this.deps.changed(this.snapshot)
  }
}
