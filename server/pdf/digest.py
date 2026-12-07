import logging

from google import genai

from config import GEMINI_API_KEY, GEMINI_DIGEST_MODEL, KNOWLEDGE_PRELOAD_MAX_CHARS
from pdf.sources import CURRENT_SOURCES
from db import get_document_chunks, list_documents, update_document_digest

logger = logging.getLogger(__name__)

# Digests get preloaded into the Live session's system prompt, and Gemini Live
# bills that prompt on every turn, so the total budget matters more than
# per-document size. Tunable via KNOWLEDGE_PRELOAD_MAX_CHARS (config.py).
MAX_SOURCE_CHARS = 250_000
MAX_KNOWLEDGE_CHARS = KNOWLEDGE_PRELOAD_MAX_CHARS

# Documents outside the curriculum (reports, needs assessments, market studies)
# are complementary context, so their digests are kept short: several of them
# must fit next to the cartillas in MAX_KNOWLEDGE_CHARS, and retrieval supplies
# the detail when a question needs it.
DIGEST_INSTRUCTIONS = {
    "curriculum": (
        "A continuación está el texto completo del documento '{name}', parte de las "
        "cartillas del currículo 'Habilidades Verdes para la Vida'.\n\n"
        "Genera un digesto de conocimiento en español: un resumen denso y fiel que preserve:\n"
        "- La estructura del documento (módulos, lecciones, secciones)\n"
        "- Definiciones, conceptos clave y mensajes centrales\n"
        "- Datos concretos: cifras, porcentajes, fechas y nombres propios\n"
        "- Ejemplos y actividades representativos\n\n"
        "No agregues información que no esté en el texto ni opiniones propias. "
        "Empieza directamente con el contenido, sin preámbulos ni frases introductorias. "
        "Escribe en prosa compacta con subtítulos. Longitud objetivo: 3000 a 8000 caracteres.\n\n"
        "TEXTO DEL DOCUMENTO:\n{text}"
    ),
    "institutional": (
        "A continuación está el texto completo del documento '{name}', un documento "
        "institucional (informe, diagnóstico, estudio o nota de actividad) del proyecto "
        "Habilidades Verdes Ya / Green Skills Now de la Fundación Colombia Incluyente "
        "y sus socios. Puede estar en otro idioma.\n\n"
        "Genera en español un digesto breve y fiel que preserve:\n"
        "- Qué es el documento: tipo, autoría o socio responsable, fecha y período que cubre\n"
        "- Sus hallazgos, conclusiones o resultados principales\n"
        "- Las cifras clave (metas, logros, porcentajes, número de participantes)\n"
        "- Recomendaciones o próximos pasos, si los hay\n\n"
        "No incluyas datos personales de participantes (nombres de personas que no sean "
        "voceros institucionales, documentos de identidad, teléfonos, correos). "
        "No agregues información que no esté en el texto ni opiniones propias. "
        "Empieza directamente con el contenido, sin preámbulos. "
        "Escribe en prosa compacta. Longitud objetivo: 1500 a 2500 caracteres.\n\n"
        "TEXTO DEL DOCUMENTO:\n{text}"
    ),
}


# The preferred model can hit 503 (high demand) at any time; digesting is an
# offline task, so quality differences between these are acceptable.
_FALLBACK_MODELS = ["models/gemini-3.1-flash-lite", "models/gemini-2.5-flash"]


async def generate_digest(genai_client, name: str, full_text: str) -> str | None:
    kind = "curriculum" if name in CURRENT_SOURCES else "institutional"
    prompt = DIGEST_INSTRUCTIONS[kind].format(name=name, text=full_text[:MAX_SOURCE_CHARS])
    models = [GEMINI_DIGEST_MODEL] + [
        m for m in _FALLBACK_MODELS if m != GEMINI_DIGEST_MODEL
    ]
    for model in models:
        try:
            resp = await genai_client.aio.models.generate_content(
                model=model, contents=prompt
            )
            digest = (resp.text or "").strip()
            if digest:
                return digest
        except Exception as e:
            logger.warning(
                "[digest] %s failed for '%s': %s", model, name, str(e)[:200]
            )
    return None


async def backfill_digests(doc_ids: list[str]):
    """Generate and persist digests for documents ingested before digests existed."""
    docs = await list_documents()
    if docs and "digest" not in docs[0]:
        logger.error(
            "[digest] documents table has no 'digest' column; "
            "run migrations/003_document_digest.sql in Supabase first"
        )
        return
    missing = [
        d
        for d in docs
        if d["id"] in doc_ids and d["status"] == "ready" and not d.get("digest")
    ]
    if not missing:
        return
    logger.info("[digest] backfilling %d documents without digest", len(missing))
    client = genai.Client(api_key=GEMINI_API_KEY)
    for doc in missing:
        try:
            chunks = await get_document_chunks(doc["id"])
            # Chunks carry overlap words; harmless redundancy for digesting.
            full_text = "\n\n".join(c["content"] for c in chunks)
            if not full_text.strip():
                continue
            digest = await generate_digest(client, doc["name"], full_text)
            if digest:
                await update_document_digest(doc["id"], digest)
                logger.info(
                    "[digest] backfilled '%s' (%d chars)", doc["name"], len(digest)
                )
        except Exception as e:
            logger.warning("[digest] backfill failed for '%s': %s", doc["name"], e)


async def build_knowledge_context(doc_ids: list[str]) -> str:
    """Concatenate stored digests of the active documents, capped to fit the system prompt."""
    if not doc_ids:
        logger.warning("[digest] no active documents to build knowledge from")
        return ""
    docs = await list_documents()
    by_id = {d["id"]: d for d in docs}
    # The curriculum cartillas are the core of Manglara's knowledge: they get
    # the preload budget first; complementary documents fill what is left.
    ordered = [by_id[i] for i in doc_ids if i in by_id]
    ordered.sort(key=lambda d: d["name"] not in CURRENT_SOURCES)
    parts: list[str] = []
    retrieval_only: list[str] = []
    total = 0
    for doc in ordered:
        digest = (doc.get("digest") or "").strip()
        if not digest:
            logger.warning(
                "[digest] active document '%s' has no digest yet; "
                "only retrieval will cover it",
                doc["name"],
            )
            retrieval_only.append(doc["name"])
            continue
        entry = f"### {doc['name']}\n{digest}"
        if total + len(entry) > MAX_KNOWLEDGE_CHARS:
            logger.info(
                "[digest] preload budget (%d chars) full; '%s' stays retrieval-only",
                MAX_KNOWLEDGE_CHARS,
                doc["name"],
            )
            retrieval_only.append(doc["name"])
            continue
        parts.append(entry)
        total += len(entry)
    if retrieval_only:
        # Name what is not preloaded so the model knows it exists and that the
        # retrieved context (not a refusal) is where its detail comes from.
        parts.append(
            "### Otros documentos de tu base (sin digesto precargado)\n"
            "Su detalle te llega como contexto recuperado cuando la pregunta lo "
            "necesita: " + "; ".join(retrieval_only) + "."
        )
    return "\n\n".join(parts)
