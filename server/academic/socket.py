"""Conversación académica autorizada, con límites y limpieza de recursos."""
import asyncio
import base64
import json
import logging
import os
import time

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from academic.curriculum import academic_prompt, lesson_source
from academic.gateway import COOKIE, gateway_call, valid_token
from academic.context_types import AcademicContext
from academic.view_context import require_view
from academic.output_gate import OutputGate, PolicyStop
from academic.read_aloud import READ_ERROR, READ_SESSION_BUDGET, ReadRejected, read_instruction, send_read_turn, source_for_reads
from academic.reviewer import AcademicReviewer
from academic.text_answer import DEFAULT_TEXT_MODEL, TextTutor
from gemini_client import GeminiLiveClient

router = APIRouter()
logger = logging.getLogger(__name__)
TURN_BUSY_ERROR = "ACADEMIC_TURN_BUSY"
TEXT_FAILED_ERROR = "ACADEMIC_TEXT_FAILED"
TEXT_BLOCKED_ERROR = "ACADEMIC_TEXT_BLOCKED"
TEXT_TURN_TIMEOUT = 90
TEXT_ANSWER_LIMIT = 6000


@router.websocket("/academic/ws/voice")
async def voice(ws: WebSocket):
    token = ws.cookies.get(COOKIE)
    if ws.headers.get("origin") != os.environ["ACADEMIC_ORIGIN"] or not valid_token(token):
        await ws.close(code=1008)
        return
    lease = None
    gemini = None
    text_tutor = None
    text_tasks = []
    reviewer = None
    gate = None
    tasks = []
    accepted = False
    stage = "SESSION_UNAVAILABLE"
    started = time.monotonic()
    # Solo conteos: nunca texto de preguntas ni respuestas. Canal "voice" si llegó audio de micrófono.
    usage = {"durationSeconds": 0, "audioInputSeconds": 0, "audioOutputSeconds": 0, "inputCharacters": 0,
             "channel": "text", "questions": 0, "answers": 0}
    try:
        academic = AcademicContext.model_validate(await gateway_call("/internal/session", {"token": token})).model_dump()
        require_view(academic, ws.query_params.get("view"))
        stage = "SOURCE_UNAVAILABLE"
        source = lesson_source(academic)
        normalized_source = source_for_reads(source)  # fuente completa, no la del prompt
        reads = {"pending": 0, "count": 0, "question": False}
        stage = "CALL_UNAVAILABLE"
        lease = await gateway_call("/internal/call/claim", {"token": token})
        await ws.accept()
        accepted = True
        stage = "MODEL_UNAVAILABLE"
        # Revisión experimental solo por activación explícita del operador.
        # El piloto transmite Live directamente, sin una segunda llamada IA.
        if os.getenv("ACADEMIC_RESPONSE_REVIEW", "false") == "true":
            reviewer = AcademicReviewer(
                os.environ["GEMINI_API_KEY"],
                os.getenv("GEMINI_REVIEW_MODEL", "gemini-3.5-flash-lite"),
                academic["lessonCode"], source,
            )
            gate = OutputGate(reviewer.review, ws.send_json)
        system_prompt = academic_prompt(academic, source)
        # Las preguntas escritas se responden con un modelo de texto (sin audio ni Live).
        text_tutor = TextTutor(os.environ["GEMINI_API_KEY"], os.getenv("GEMINI_TEXT_MODEL", DEFAULT_TEXT_MODEL), system_prompt)
        # Live solo se conecta al empezar voz o lectura en voz alta.
        live_ready = asyncio.Event()
        live_lock = asyncio.Lock()
        text_turn = {"busy": False}

        async def transcript(role, text):
            await ws.send_json({"type": "transcript", "role": role, "text": text})

        async def turn_complete():
            await ws.send_json({"type": "turn_complete"})

        async def spoken_question(_text):
            if not reads["pending"]:
                reads["question"] = True
                usage["questions"] += 1

        model_turn_complete = gate.complete if gate else turn_complete

        async def counted_turn_complete():
            # Los turnos de lectura no cuentan como respuestas; sí cuentan duración y audio.
            if reads["pending"]:
                reads["pending"] -= 1
            else:
                reads["question"] = False
                usage["answers"] += 1
            await model_turn_complete()

        async def interrupted():
            reads["pending"] = 0
            reads["question"] = False
            await ws.send_json({"type": "interrupted"})

        async def gated_interrupt():
            reads["pending"] = 0
            reads["question"] = False
            await gate.interrupt()

        async def ensure_live():
            nonlocal gemini, stage
            async with live_lock:
                if live_ready.is_set():
                    return
                stage = "MODEL_UNAVAILABLE"
                gemini = GeminiLiveClient(
                    api_key=os.environ["GEMINI_API_KEY"],
                    model=os.getenv("GEMINI_LIVE_MODEL"),
                    voice=os.getenv("GEMINI_VOICE_NAME"),
                )
                gemini.transcript_callback = gate.transcript if gate else transcript
                gemini.turn_complete_callback = counted_turn_complete
                gemini.on_user_turn_complete = spoken_question
                gemini.interrupt_callback = gated_interrupt if gate else interrupted
                await asyncio.wait_for(gemini.connect(system_prompt=system_prompt), timeout=20)
                live_ready.set()

        async def answer_text(question):
            """Respuesta escrita en streaming. Un fallo avisa al alumno pero conserva la sesión."""
            produced = ""
            try:
                async def run():
                    nonlocal produced
                    async for piece in text_tutor.stream(question):
                        produced += piece
                        if len(produced) > TEXT_ANSWER_LIMIT:
                            raise ValueError("TURN_LIMIT")
                        if not reviewer:  # sin revisión se emite a medida que llega
                            await transcript("model", piece)

                await asyncio.wait_for(run(), timeout=TEXT_TURN_TIMEOUT)
                if not produced.strip():
                    raise ValueError("EMPTY_ANSWER")
                if reviewer:  # con revisión: respuesta completa revisada antes de enviarla
                    previous = [{"question": q, "answer": a} for q, a in text_tutor.history[-3:]]
                    approved = await asyncio.wait_for(reviewer.review(question, produced, previous, None), timeout=20)
                    if approved is not True:
                        await ws.send_json({"type": "error", "message": TEXT_BLOCKED_ERROR})
                        return
                    await transcript("model", produced)
                text_tutor.remember(question, produced)
                usage["answers"] += 1
                await turn_complete()
            except WebSocketDisconnect:
                raise
            except Exception as error:
                logger.warning("Academic text answer failed: %s", type(error).__name__)
                try:
                    await ws.send_json({"type": "error", "message": TEXT_FAILED_ERROR})
                except Exception:
                    pass
            finally:
                text_turn["busy"] = False

        await ws.send_json({"type": "session_ready"})
        last_seen = time.monotonic()

        async def incoming():
            nonlocal last_seen
            window_start, count, received_bytes = time.monotonic(), 0, 0
            async for raw in ws.iter_text():
                last_seen = time.monotonic()
                if last_seen - window_start > 5:
                    window_start, count, received_bytes = last_seen, 0, 0
                count += 1
                received_bytes += len(raw)
                if count > 300 or len(raw) > 100000 or received_bytes > 500000:
                    raise ValueError("ACADEMIC_MESSAGE_LIMIT")
                msg = json.loads(raw)
                if not isinstance(msg, dict):
                    raise ValueError("ACADEMIC_MESSAGE_INVALID")
                kind, data = msg.get("type"), msg.get("data")
                if kind == "ping":
                    continue
                if kind == "text" and isinstance(data, str) and 0 < len(data) <= 4000:
                    # Texto a texto: nunca entra al canal Live. Durante una llamada la respuesta
                    # escrita llega igual y la llamada continúa (el audio no se toca).
                    if reads["pending"] or reads["question"] or text_turn["busy"] or (gate and gate.busy):
                        # Una lectura u otra pregunta en curso: no mezclar turnos ni cerrar la sesión.
                        await ws.send_json({"type": "error", "message": TURN_BUSY_ERROR})
                        continue
                    text_turn["busy"] = True
                    usage["inputCharacters"] += len(data)
                    usage["questions"] += 1
                    text_tasks[:] = [t for t in text_tasks if not t.done()]
                    text_tasks.append(asyncio.create_task(answer_text(data)))
                elif kind == "read":
                    # Un turno de lectura o pregunta a la vez; error propio sin cerrar la conexión.
                    try:
                        if (reads["pending"] or reads["question"] or text_turn["busy"] or (gate and gate.busy)
                                or reads["count"] >= READ_SESSION_BUDGET):
                            raise ReadRejected(READ_ERROR)
                        instruction = read_instruction(msg.get("text"), msg.get("pace"), normalized_source)
                    except ReadRejected:
                        await ws.send_json({"type": "error", "message": READ_ERROR})
                        continue
                    await ensure_live()
                    if gate:
                        gate.begin_read(instruction)
                    reads["count"] += 1
                    reads["pending"] += 1
                    await send_read_turn(gemini, instruction)
                elif kind == "audio" and isinstance(data, str):
                    pcm = base64.b64decode(data, validate=True)
                    if len(pcm) > 32000:
                        raise ValueError("ACADEMIC_AUDIO_LIMIT")
                    usage["channel"] = "voice"
                    await ensure_live()
                    # Voz pausada durante generación/revisión/reproducción: no mezclar turnos.
                    if not gate or gate.accepts_input:
                        usage["audioInputSeconds"] += len(pcm) / 32000
                        await gemini.send_audio_pcm16_16k(pcm)
                else:
                    raise ValueError("ACADEMIC_MESSAGE_INVALID")

        async def outgoing():
            await live_ready.wait()
            async for chunk in gemini.receive_loop():
                usage["audioOutputSeconds"] += len(chunk) / 48000
                if gate:
                    await gate.audio(chunk)
                else:
                    await ws.send_json({"type": "audio", "data": base64.b64encode(chunk).decode()})

        async def heartbeat():
            while True:
                await asyncio.sleep(10)
                if gate:
                    gate.check_deadline()
                if time.monotonic() - last_seen > 30:
                    raise ValueError("ACADEMIC_HEARTBEAT_EXPIRED")
                await gateway_call("/internal/call/renew", {"token": token, **lease})

        tasks = [asyncio.create_task(coro()) for coro in (incoming, outgoing, heartbeat)]
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    except WebSocketDisconnect:
        pass
    except PolicyStop as error:
        logger.info("Academic output discarded: %s", str(error))
        if accepted:
            try:
                await ws.send_json({"type": "error", "message": str(error)})
            except Exception:
                pass
    except Exception:
        logger.exception("Academic connection failed: %s", stage)
        if accepted:
            try:
                await ws.send_json({"type": "error", "message": "Tutoría no disponible. Código: " + stage})
            except Exception:
                pass
    finally:
        for task in tasks + text_tasks:
            task.cancel()
        await asyncio.gather(*tasks, *text_tasks, return_exceptions=True)
        if text_tutor:
            try:
                await asyncio.wait_for(text_tutor.close(), timeout=3)
            except Exception:
                pass
        if gate:
            gate.close()
        if reviewer:
            try:
                await asyncio.wait_for(reviewer.close(), timeout=3)
            except Exception:
                pass
        if gemini:
            try:
                await asyncio.wait_for(gemini.close(), timeout=5)
            except Exception:
                pass
        if lease:
            try:
                usage["durationSeconds"] = time.monotonic() - started
                await gateway_call("/internal/call/release", {"token": token, **lease, "usage": usage})
            except Exception:
                pass
        try:
            await ws.close(code=1000)
        except Exception:
            pass
