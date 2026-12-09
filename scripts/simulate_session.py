"""Conversación automática con Manglara para medir consumo real sin hablar.

Reproduce lo que hace `/ws/voice` (main.py): mismo prompt, mismo conocimiento
precargado, misma compresión de ventana y misma recuperación de contexto (RAG)
por pregunta. La diferencia: las preguntas entran como texto, no como audio, así
que el historial crece un poco menos que en una llamada real (sin el audio de la
persona). La voz de Manglara sí es real y se cobra como en producción.

Uso (desde la raíz del repo):
    server\\.venv\\Scripts\\python.exe scripts\\simulate_session.py --turns 40 > sim.log
    server\\.venv\\Scripts\\python.exe scripts\\analyze_usage.py sim.log

Cada intervención cuesta dinero real (unos COP 200 a 400 con el contexto actual).
"""

import argparse
import asyncio
import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

QUESTIONS = [
    "Hola Manglara, cuéntame qué es el currículo Habilidades Verdes para la Vida.",
    "¿Cuántos módulos tiene y cómo se llaman?",
    "Explícame el módulo 1 con un ejemplo de la vida diaria.",
    "¿Qué dice sobre los impactos diferenciados del cambio climático según el género?",
    "Hablame del módulo 2, ¿qué es la economía circular?",
    "¿Cómo se conecta el currículo con los ODS?",
    "¿Qué ODS certifica la Fundación Colombia Incluyente?",
    "¿Cuántas vinculaciones laborales reportó la Ruta de Empleabilidad en 2026?",
    "Cuéntame del módulo 3 y la huella ecológica.",
    "¿Qué es la huella hídrica y cómo la puedo reducir en casa?",
    "¿Quiénes hicieron el currículo y quién lo financia?",
    "Explícame el módulo 4 sobre campañas y activismo.",
    "¿Cómo diseño una campaña comunitaria pequeña en mi barrio?",
    "¿Qué trata el módulo 5 sobre empleos verdes?",
    "¿Qué es el IKIGAI y cómo se usa en el módulo 5?",
    "¿Qué son las metas SMART?",
    "¿Cuántas horas de formación tiene en total el currículo?",
    "¿Se pueden tomar los módulos por separado?",
    "¿Qué enfoques transversales tiene el currículo?",
    "Háblame de la Masterclass de educación verde en Barranquilla.",
    "¿Qué es Ruta Manglar?",
    "¿Qué es el módulo Tejiendo Verde?",
    "Dame tres hábitos sostenibles para el hogar según el módulo 3.",
    "¿Qué es la resiliencia comunitaria?",
    "¿Qué saberes indígenas menciona el módulo 2?",
    "¿Qué porcentaje de empleos verdes ocupan los hombres en Colombia?",
    "¿Qué brechas reconoce la fundación en sus resultados?",
    "¿Qué dice el currículo sobre el cuidado y la corresponsabilidad?",
    "¿Cómo puedo ahorrar agua según las lecciones?",
    "¿Qué es un estilo de vida sostenible realista?",
    "Explícame los límites planetarios en palabras sencillas.",
    "¿Qué sectores de empleo verde hay en el Caribe colombiano?",
    "¿Cómo se emprende de forma sostenible?",
    "¿Qué lecciones aprendió el proyecto Habilidades Verdes Ya?",
    "¿Qué dice el análisis de necesidades del proyecto?",
    "Resúmeme el estudio de mercado de empleos verdes.",
    "¿Qué es la certificación ODS de la fundación y cuánto dura?",
    "¿Qué puedo hacer para reducir residuos en mi trabajo?",
    "¿Cómo se relaciona el módulo 4 con la justicia climática?",
    "¿Para quién está dirigido el currículo?",
    "Gracias, resume lo más importante de esta conversación.",
]


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--turns", type=int, default=40)
    ap.add_argument("--think-s", type=float, default=1.0, help="pausa entre preguntas")
    ap.add_argument("--max-seconds", type=int, default=1500)
    ap.add_argument("--turn-timeout", type=int, default=90)
    args = ap.parse_args()

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s", datefmt="%H:%M:%S",
        stream=sys.stdout,
    )
    # Silenciar el ruido de transcripción palabra por palabra.
    logging.getLogger("httpx").setLevel(logging.WARNING)

    from db import list_active_documents
    from gemini_client import GeminiLiveClient
    from pdf.digest import build_knowledge_context
    from pdf.retrieval import RecentChunks, retrieve_context
    from prompt import CONTEXT_NOTE, LANGUAGE_REMINDER, build_system_prompt

    log = logging.getLogger("sim")
    docs = await list_active_documents()
    ids = [d["id"] for d in docs]
    knowledge = await build_knowledge_context(ids)

    gemini = GeminiLiveClient()
    gemini.log_transcripts = False
    done = asyncio.Event()

    async def on_turn_complete():
        done.set()

    gemini.turn_complete_callback = on_turn_complete
    await gemini.connect(system_prompt=build_system_prompt(knowledge))

    async def drain():
        try:
            async for _ in gemini.receive_loop():
                pass
        except Exception as e:  # sesión cerrada por límite o por Google
            log.info("receive_loop terminó: %s", str(e)[:120])

    reader = asyncio.create_task(drain())
    recent = RecentChunks()
    started = time.monotonic()
    done_turns = 0
    for i in range(args.turns):
        if time.monotonic() - started > args.max_seconds or reader.done():
            break
        q = QUESTIONS[i % len(QUESTIONS)]
        try:
            ctx = await retrieve_context(ids, q, recent=recent)
            if ctx:
                await gemini.inject_context(CONTEXT_NOTE + "\n\n" + ctx)
            if i and i % 4 == 0:
                await gemini.inject_context(LANGUAGE_REMINDER)
            done.clear()
            await gemini.send_text(q)
            await asyncio.wait_for(done.wait(), timeout=args.turn_timeout)
            done_turns += 1
        except asyncio.TimeoutError:
            log.info("turno %d sin turn_complete en %ds; sigo", i + 1, args.turn_timeout)
        except Exception as e:
            log.info("fallo en turno %d: %s", i + 1, str(e)[:120])
            break
        await asyncio.sleep(args.think_s)

    log.info("simulación terminada: %d turnos en %.0f s", done_turns, time.monotonic() - started)
    reader.cancel()
    await gemini.close()


asyncio.run(main())
