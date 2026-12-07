import logging
from collections import OrderedDict

import db
from config import RAG_MAX_CHARS, RAG_TOP_K
from knowledge.embedding import embed_texts

logger = logging.getLogger(__name__)


class RecentChunks:
    """Fragmentos ya inyectados en la conversación, con memoria acotada.

    Gemini Live cobra el historial en cada turno: reinyectar el mismo fragmento
    en preguntas seguidas del mismo tema lo paga varias veces sin aportar nada.
    La memoria es corta (los últimos `limit` fragmentos) porque la compresión de
    ventana acaba descartando los turnos viejos: un fragmento visto hace mucho
    puede haber salido del contexto y debe poder volver a inyectarse.
    """

    def __init__(self, limit: int = 12):
        self._limit = limit
        self._seen: OrderedDict[tuple, None] = OrderedDict()

    @staticmethod
    def _key(chunk: dict) -> tuple:
        return (chunk.get("document_id"), chunk.get("page_num"), chunk.get("chunk_index"))

    def __contains__(self, chunk: dict) -> bool:
        return self._key(chunk) in self._seen

    def add(self, chunk: dict) -> None:
        key = self._key(chunk)
        self._seen.pop(key, None)
        self._seen[key] = None
        while len(self._seen) > self._limit:
            self._seen.popitem(last=False)


def assemble_context(chunks: list[dict], max_chars: int = RAG_MAX_CHARS) -> str:
    return "\n\n---\n\n".join(_assemble_entries(chunks, max_chars)[0])


def _assemble_entries(chunks: list[dict], max_chars: int) -> tuple[list[str], list[dict]]:
    parts: list[str] = []
    used: list[dict] = []
    total = 0
    for c in chunks:
        header = f"[Página {c['page_num']}]"
        content = c["content"].strip()
        entry = f"{header}\n{content}"
        if total + len(entry) > max_chars:
            break
        parts.append(entry)
        used.append(c)
        total += len(entry)
    return parts, used


async def retrieve_context(
    document_ids: str | list[str],
    query: str,
    top_k: int = RAG_TOP_K,
    recent: RecentChunks | None = None,
) -> str:
    # Ya no hay modelo ONNX local: el embedding es una llamada de red vía
    # `embed_texts()`, y se espera directamente en el event loop (no bloquea
    # el streaming de audio del WS porque se lanza con asyncio.create_task).
    embedding = (await embed_texts([query], task_type="RETRIEVAL_QUERY"))[0]
    if isinstance(document_ids, str):
        chunks = await db.search_chunks(document_ids, embedding, top_k=top_k)
    else:
        chunks = await db.search_chunks_multi(list(document_ids), embedding, top_k=top_k)
    if recent is not None:
        chunks = [c for c in chunks if c not in recent]
    if not chunks:
        return ""
    parts, used = _assemble_entries(chunks, RAG_MAX_CHARS)
    if recent is not None:
        for c in used:
            recent.add(c)
    return "\n\n---\n\n".join(parts)
