import { useCallback, useEffect, useRef, useState } from 'react'
import { AvatarController } from '../../components/avatar/avatar-controller'
import { VoiceClient } from '../../lib/voice-client'
import type { AcademicContext, AcademicMessage } from './academic-types'
import { getAcademicContext } from './academic-service'
import { connectAcademicFrame } from './academic-embed'
import { academicError, academicErrorAction, TURN_BUSY_MAX_RETRIES, TURN_BUSY_RETRY_MS } from './academic-error'
import type { AcademicStatus, ReadAction, ReadParagraph } from './academic-embed-types'
import { ReadAloudController, type ReadPace, type ReadSnapshot } from './read-aloud-controller'
import { preloadAvatar } from '../../components/app-shell/preload-avatar'
import { avatarShouldRender, shouldLoadAvatar, stageCameraDistance, stageFps, stageMode, stagePixelRatio } from './panel-stage-state'

/** Agrega un fragmento al hilo: el mismo rol continúa el mensaje (streaming), otro rol abre uno nuevo. */
export const appendMessage = (items: AcademicMessage[], role: AcademicMessage['role'], text: string): AcademicMessage[] => {
  const last = items.at(-1)
  if (last?.role === role) return [...items.slice(0, -1), { ...last, text: (last.text + text).slice(-20000) }]
  return [...items.slice(-99), { role, text }]
}

const IDLE_READING: ReadSnapshot = { status: 'idle', index: 0, total: 0, id: null, pace: 'normal' }

/** Gestiona tutor incrustado y libera captura/conexiones al salir de actividad. */
export const useAcademicTutor = () => {
  const container = useRef<HTMLDivElement | null>(null)
  const conversation = useRef<HTMLDivElement | null>(null)
  const avatar = useRef<AvatarController | null>(null)
  const client = useRef<VoiceClient | null>(null)
  const heartbeat = useRef<ReturnType<typeof setInterval> | undefined>(undefined)
  const connectionTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const responseTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const active = useRef(false)
  const awaiting = useRef(false)
  const speakingNow = useRef(false)
  const audioOutput = useRef(false)
  // Pregunta escrita en curso: su respuesta es solo texto (sin avatar ni audio).
  const textTurn = useRef(false)
  const frame = useRef<ReturnType<typeof connectAcademicFrame> | null>(null)
  const tapGeneration = useRef(0)
  const avatarLive = useRef(false)
  const [academic, setAcademic] = useState<AcademicContext | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [avatarError, setAvatarError] = useState(false)
  const [avatarReady, setAvatarReady] = useState(false)
  const [connected, setConnected] = useState(false)
  const [speaking, setSpeaking] = useState(false)
  const [panelLayout, setPanelLayout] = useState(false)
  // Full-screen tutor (standalone or the Moodle activity): the avatar stage is always on screen. The host announces
  // the docked panel within milliseconds; until then (grace period) no avatar is created.
  const [fullLayout, setFullLayout] = useState(false)
  // Stage on screen + page visible: the avatar renders (and animates) only then.
  const [stageOnScreen, setStageOnScreen] = useState(false)
  const [pageVisible, setPageVisible] = useState(() => document.visibilityState !== 'hidden')
  const [readable, setReadable] = useState(false)
  const [callActive, setCallActive] = useState(false)
  const inFrame = window.parent !== window
  const [muted, setMuted] = useState(false)
  const [showTranscript, setShowTranscript] = useState(false)
  const [caption, setCaption] = useState('')
  const freshTurn = useRef(true)
  const silenced = useRef(false)
  const sessionReady = useRef(false)
  const pendingRead = useRef<{ paragraphs: ReadParagraph[]; start: number } | null>(null)
  const queuedText = useRef<string | null>(null)
  const inFlightText = useRef<{ text: string; retries: number } | null>(null)
  const startRef = useRef<(voice: boolean) => Promise<void>>(async () => {})
  const [reading, setReading] = useState<ReadSnapshot>(IDLE_READING)
  const reader = useRef<ReadAloudController | null>(null)
  if (!reader.current) {
    reader.current = new ReadAloudController({
      speak: (text, pace, next) => client.current?.sendRead(text, pace, next) ?? false,
      progress: (state, id, index, total) => frame.current?.readProgress(state, id, index, total),
      silence: (on) => { silenced.current = on; tapGeneration.current++; client.current?.setPlaybackSilenced(on); if (on) avatar.current?.interrupt() },
      sendQuestion: () => {
        const text = queuedText.current
        queuedText.current = null
        if (text) { textTurn.current = true; prepareResponseRef.current(); inFlightText.current = { text, retries: 0 }; client.current?.sendText(text) }
      },
      changed: setReading,
      unreadable: () => setMessages((items) => [...items.slice(-99), { role: 'model', text: 'No pude leer esta página en voz alta.' }]),
      after: (ms, run) => { const timer = setTimeout(run, ms); return () => clearTimeout(timer) },
    })
  }
  const prepareResponseRef = useRef<() => void>(() => {})
  const ensureAudioRef = useRef<() => Promise<void>>(async () => {})
  const pendingQuestion = useRef<string | null>(null)
  const [connecting, setConnecting] = useState(false)
  const [responding, setResponding] = useState(false)
  const [hasResponse, setHasResponse] = useState(false)
  const [messages, setMessages] = useState<AcademicMessage[]>([])

  useEffect(() => {
    if (messages.length > 0 && conversation.current) conversation.current.scrollTop = conversation.current.scrollHeight
  }, [messages])

  const stop = useCallback(() => {
    active.current = false
    awaiting.current = false
    speakingNow.current = false
    audioOutput.current = false
    textTurn.current = false
    clearInterval(heartbeat.current)
    clearTimeout(connectionTimer.current)
    clearTimeout(responseTimer.current)
    pendingQuestion.current = null
    pendingRead.current = null
    queuedText.current = null
    sessionReady.current = false
    reader.current?.reset()
    client.current?.disconnect()
    client.current = null
    avatar.current?.interrupt()
    setConnected(false)
    setSpeaking(false)
    setConnecting(false)
    setResponding(false)
    setCallActive(false)
    setMuted(false)
    setShowTranscript(false)
  }, [])

  useEffect(() => {
    if (!academic) return
    if (!inFrame) { setFullLayout(true); return }
    const timer = setTimeout(() => setFullLayout(true), 1000)
    return () => clearTimeout(timer)
  }, [academic, inFrame])

  useEffect(() => {
    if (!academic) return
    const embedded = connectAcademicFrame(academic.parentOrigin, stop, () => setPanelLayout(true), {
      setReadable,
      read: (paragraphs, start) => {
        if (sessionReady.current) void ensureAudioRef.current().then(() => reader.current?.load(paragraphs, start))
        else { pendingRead.current = { paragraphs, start }; void startRef.current(false) }
      },
      readControl: (action: ReadAction) => {
        const current = reader.current
        if (action === 'pause') current?.pause()
        else if (action === 'resume') current?.resume()
        else if (action === 'stop') current?.stop()
        else current?.step(action === 'next' ? 1 : -1)
      },
    })
    frame.current = embedded
    return () => { embedded.dispose(); frame.current = null }
  }, [academic, stop])

  useEffect(() => {
    if (error) frame.current?.error()
  }, [error])

  useEffect(() => {
    const abort = new AbortController()
    void getAcademicContext(abort.signal).then(setAcademic)
      .catch((cause: unknown) => { if (!abort.signal.aborted) setError(cause instanceof Error ? cause.message : 'No se pudo validar sesión.') })
    return () => abort.abort()
  }, [])

  // The character loads in the background as soon as the layout is decided (panel or full screen), without blocking
  // the composer. It renders only while its stage is on screen and the page is visible. It receives a copy of the
  // audio for lip-sync; playback never depends on it.
  const avatarWanted = shouldLoadAvatar(panelLayout, fullLayout)
  const mode = stageMode(callActive, reading.status)
  const avatarActive = avatarShouldRender(avatarWanted, avatarReady, stageOnScreen, pageVisible)
  const feedTap = useCallback((pcm: ArrayBuffer, delayMs: number) => {
    const generation = tapGeneration.current
    setTimeout(() => {
      if (generation === tapGeneration.current && !silenced.current) avatar.current?.feedAudio(pcm)
    }, delayMs)
  }, [])
  useEffect(() => {
    if (panelLayout) preloadAvatar()
  }, [panelLayout])
  useEffect(() => {
    const node = container.current
    if (!node || typeof IntersectionObserver === 'undefined') { setStageOnScreen(true); return }
    const observer = new IntersectionObserver((entries) => setStageOnScreen(entries.some((entry) => entry.isIntersecting)))
    observer.observe(node)
    const onVisibility = () => setPageVisible(document.visibilityState !== 'hidden')
    document.addEventListener('visibilitychange', onVisibility)
    return () => { observer.disconnect(); document.removeEventListener('visibilitychange', onVisibility) }
  }, [])
  useEffect(() => {
    if (!avatarWanted || avatar.current || !container.current) return
    // Parsing the model is one long task: let the composer paint and become interactive first, then load in idle time.
    const node = container.current
    let cancelled = false
    const create = () => {
      if (cancelled || avatar.current) return
      const controller = new AvatarController(node, {
        onReady: () => setAvatarReady(true),
        onError: () => setAvatarError(true),
      }, { maxPixelRatio: stagePixelRatio(panelLayout), cameraDistance: stageCameraDistance(panelLayout) })
      avatar.current = controller
      void controller.init().catch(() => setAvatarError(true))
    }
    const idle = (window as { requestIdleCallback?: (run: () => void, options?: { timeout: number }) => number }).requestIdleCallback
    let handle: number | undefined
    const frame = requestAnimationFrame(() => { handle = idle ? idle(create, { timeout: 600 }) : window.setTimeout(create, 150) })
    return () => { cancelled = true; cancelAnimationFrame(frame); if (handle !== undefined && !idle) clearTimeout(handle) }
  }, [avatarWanted, panelLayout])
  useEffect(() => () => { stop(); avatar.current?.dispose(); avatar.current = null }, [stop])
  useEffect(() => {
    avatarLive.current = avatarActive
    client.current?.setAudioTap(avatarActive ? feedTap : null)
    if (avatarActive) {
      avatar.current?.setFrameRate(stageFps(mode, panelLayout))
      void avatar.current?.activate().catch(() => setAvatarError(true))
    } else avatar.current?.deactivate()
  }, [avatarActive, feedTap, mode, panelLayout])

  useEffect(() => {
    avatar.current?.setState(speaking ? 'speaking' : connected ? 'listening' : 'idle')
  }, [speaking, connected])

  useEffect(() => {
    client.current?.setInputSuppressed(speaking || responding)
  }, [speaking, responding])

  useEffect(() => {
    window.addEventListener('pagehide', stop)
    return () => window.removeEventListener('pagehide', stop)
  }, [stop])

  const prepareResponse = () => {
    awaiting.current = true
    setResponding(true)
    setHasResponse(false)
    client.current?.setInputSuppressed(true)
    clearTimeout(responseTimer.current)
    responseTimer.current = setTimeout(() => {
      setError('Respuesta tardó demasiado. Vuelve a iniciar tutoría desde Moodle. Código: RESPONSE_TIMEOUT')
      stop()
    }, 90000)
  }

  /** Activa la reproducción (y el avatar) solo cuando hay voz: llamada o lectura en voz alta. */
  const ensureAudio = async (connection: VoiceClient | null = client.current) => {
    if (!connection || audioOutput.current) return
    audioOutput.current = true
    // Audio always plays through the built-in queue; the avatar only gets a copy while it is on screen.
    connection.setAudioTap(avatarLive.current ? feedTap : null)
    await connection.startPlayback()
  }
  ensureAudioRef.current = () => ensureAudio().catch(() => { audioOutput.current = false })

  const start = async (voice: boolean) => {
    if (!academic || active.current) return
    active.current = true
    setError(null)
    setConnecting(true)
    connectionTimer.current = setTimeout(() => {
      setError('Conexión tardó demasiado. Puedes continuar actividad Moodle. Código: CONNECTION_TIMEOUT')
      stop()
    }, 30000)
    const origin = window.location.origin.replace(/^https:/, 'wss:')
    const connection = new VoiceClient({
      onSessionReady: () => {
        clearTimeout(connectionTimer.current)
        if (!active.current) return
        sessionReady.current = true
        setConnected(true)
        setConnecting(false)
        const queued = pendingQuestion.current
        pendingQuestion.current = null
        if (queued) setTimeout(() => sendRef.current(queued), 0)
        const read = pendingRead.current
        pendingRead.current = null
        if (read) void ensureAudioRef.current().then(() => reader.current?.load(read.paragraphs, read.start))
      },
      onTranscript: (role, text) => {
        if (role === 'user') reader.current?.voiceQuestion()
        else reader.current?.modelActivity()
        // Respuesta escrita: solo texto en el hilo, sin avatar ni subtítulo de voz.
        const typed = role === 'model' && textTurn.current
        // La voz de una lectura no se vuelca al hilo: es el texto de la lección.
        if (role === 'model' && !typed && reader.current?.readTurn) { if (!silenced.current) avatar.current?.feedTranscript(text); return }
        setMessages((items) => appendMessage(items, role, text))
        if (role === 'model' && !typed) {
          if (!silenced.current) avatar.current?.feedTranscript(text)
          const fresh = freshTurn.current
          freshTurn.current = false
          setCaption((current) => ((fresh ? '' : current) + text).slice(-400))
        }
      },
      onTurnComplete: () => {
        reader.current?.turnComplete()
        freshTurn.current = true
        if (!textTurn.current) avatar.current?.notifyEnd()
        textTurn.current = false
        clearTimeout(responseTimer.current)
        awaiting.current = false
        setResponding(false)
        setHasResponse(true)
      },
      onResponsePending: prepareResponse,
      onSpeakingChange: (speaking) => {
        speakingNow.current = speaking
        setSpeaking(speaking)
        reader.current?.speaking(speaking)
        client.current?.setInputSuppressed(speaking || awaiting.current)
      },
      onInterrupted: () => {
        tapGeneration.current++
        reader.current?.voiceQuestion()
        avatar.current?.interrupt()
        clearTimeout(responseTimer.current)
        awaiting.current = false
        setResponding(false)
      },
      onError: (message) => {
        const action = academicErrorAction(message)
        if (action === 'read-rejected') return reader.current?.rejected()
        if (action === 'read-unavailable') return reader.current?.unavailable()
        if (action === 'text-failed') {
          // La respuesta escrita falló: se avisa en el hilo y la sesión sigue abierta.
          clearTimeout(responseTimer.current)
          awaiting.current = false
          textTurn.current = false
          setResponding(false)
          reader.current?.modelActivity()
          reader.current?.turnComplete()
          setMessages((items) => [...items.slice(-99), { role: 'model', text: academicError(message) }])
          return
        }
        if (action === 'turn-busy') {
          // Una lectura aún ocupa el turno: la sesión sigue y la pregunta se reintenta en breve.
          const pending = inFlightText.current
          if (pending && pending.retries < TURN_BUSY_MAX_RETRIES) {
            pending.retries += 1
            setTimeout(() => { if (active.current) client.current?.sendText(pending.text) }, TURN_BUSY_RETRY_MS)
          }
          return
        }
        setError(academicError(message))
        stop()
      },
      onConnectionChange: (state) => {
        if (state === 'disconnected' && active.current) {
          setError('Conexión finalizada. Puedes volver a iniciar desde Moodle.'); stop()
        }
      },
    }, `${origin}/academic/ws/voice?view=${academic.viewKey}`)
    client.current = connection
    try {
      // Sesión de texto: sin audio ni micrófono. La salida de voz se activa al empezar llamada o lectura.
      if (voice) await ensureAudio(connection)
      if (!active.current) { connection.disconnect(); return }
      await connection.connect()
      if (!active.current) { connection.disconnect(); return }
      if (voice) {
        await connection.startMic({ camera: false })
        if (!active.current) { connection.disconnect(); return }
        setCallActive(true)
      }
      heartbeat.current = setInterval(() => connection.sendHeartbeat(), 10000)
    } catch {
      if (active.current) setError('No se pudo iniciar tutoría o sonido. Reintenta y revisa permisos de audio.')
      stop()
    }
  }

  const send = (text: string) => {
    const trimmed = text.trim()
    const current = reader.current
    const duringRead = Boolean(current?.readTurn)
    if (!trimmed || trimmed.length > 4000 || awaiting.current || queuedText.current || !client.current) return false
    if (speakingNow.current && !duringRead) return false
    setMessages((items) => [...items.slice(-99), { role: 'user', text: trimmed }])
    if (current && !current.beforeQuestion()) { queuedText.current = trimmed; return true }
    inFlightText.current = { text: trimmed, retries: 0 }
    textTurn.current = true
    if (!client.current.sendText(trimmed)) { textTurn.current = false; return false }
    prepareResponse()
    return true
  }
  const sendRef = useRef(send)
  startRef.current = start
  prepareResponseRef.current = prepareResponse
  sendRef.current = send
  /** Pregunta escrita: abre antes la sesión de texto si todavía no existe. */
  const ask = (text: string) => {
    const trimmed = text.trim()
    if (!trimmed || trimmed.length > 4000) return false
    if (connected) return send(trimmed)
    if (active.current || !academic) return false
    pendingQuestion.current = trimmed
    void start(false)
    return true
  }
  /** Inicia la llamada de voz: reutiliza la sesión de texto abierta o crea una nueva. */
  const startCall = async () => {
    if (callActive) return
    if (!connected || !client.current) return start(true)
    try {
      await ensureAudio()
      await client.current.startMic({ camera: false })
      setCaption('')
      setCallActive(true)
    } catch {
      setError('No se pudo activar el micrófono. Revisa permisos de audio o sigue por texto.')
    }
  }
  /** Termina solo la voz: el panel y la sesión de texto siguen abiertos. */
  const endCall = () => {
    client.current?.stopMic()
    setCallActive(false)
    setMuted(false)
    setShowTranscript(false)
  }
  const toggleMute = () => {
    client.current?.setMicEnabled(muted)
    setMuted(!muted)
  }
  const readControl = (action: ReadAction) => {
    const current = reader.current
    if (action === 'pause') current?.pause()
    else if (action === 'resume') current?.resume()
    else if (action === 'stop') current?.stop()
    else current?.step(action === 'next' ? 1 : -1)
  }
  const setReadPace = (pace: ReadPace) => reader.current?.setPace(pace)
  const readActive = reading.status === 'reading' || reading.status === 'asking'
  const readPlayer = reading.status === 'reading' || reading.status === 'asking' || reading.status === 'paused'
  const status: AcademicStatus = connecting ? 'connecting' : callActive ? 'call' : readActive ? 'reading' : reading.status === 'paused' && !speaking ? 'ready' : speaking ? 'speaking' : responding ? 'responding' : 'ready'
  useEffect(() => { frame.current?.status(status) }, [status, academic])
  const requestRead = () => frame.current?.readRequest()
  const close = () => { stop(); frame.current?.close() }
  const canStart = Boolean(academic && (avatarReady || avatarError) && !connected && !connecting)
  /** Pregunta escrita en curso sin ningún fragmento de respuesta todavía: muestra "escribiendo". */
  const typing = responding && textTurn.current && messages.at(-1)?.role === 'user'
  return { typing, container, conversation, avatarActive, avatarWanted, stageMode: mode, academic, error, avatarError, avatarReady, canStart, panelLayout, connected, speaking, connecting, responding, hasResponse, messages, readable, callActive, muted, caption, showTranscript, setShowTranscript, startCall, endCall, toggleMute, start, close, stop, send, ask, requestRead, reading, readActive, readPlayer, readControl, setReadPace, status }
}

export type AcademicTutor = ReturnType<typeof useAcademicTutor>
