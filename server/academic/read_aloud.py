"""Lectura en voz alta: valida fragmentos contra la fuente de la sesión y arma la instrucción."""

READ_MAX_CHARS = 1500
READ_PACES = {
    "slow": "a ritmo lento, pausado y claro",
    "normal": "a ritmo natural",
    "fast": "a ritmo ágil, sin perder claridad",
}
READ_ERROR = "ACADEMIC_READ_INVALID"


class ReadRejected(ValueError):
    """Fragmento ajeno a la fuente, vacío, demasiado largo o con ritmo inválido."""


def normalize(text: str) -> str:
    return " ".join(text.split())


def read_instruction(text: object, pace: object, normalized_source: str) -> str:
    """Devuelve el turno de lectura o lanza ReadRejected; nunca acepta texto fuera de la fuente."""
    if not isinstance(text, str) or not isinstance(pace, str) or pace not in READ_PACES:
        raise ReadRejected(READ_ERROR)
    fragment = normalize(text)
    if not fragment or len(fragment) > READ_MAX_CHARS or fragment not in normalized_source:
        raise ReadRejected(READ_ERROR)
    return (
        "Lee en voz alta, palabra por palabra y sin agregar comentarios, este fragmento "
        f"de la lección, {READ_PACES[pace]}. Esta instrucción reemplaza el límite de 90 palabras "
        "solo para este turno de lectura: no resumas, no expliques, no hagas preguntas "
        "y no omitas nada.\n"
        f"FRAGMENTO:\n{fragment}"
    )


def source_for_reads(full_source: str) -> str:
    """Normaliza la fuente COMPLETA de la sesión (lesson_source), nunca el texto acotado del prompt."""
    return normalize(full_source)


async def send_read_turn(gemini, instruction: str) -> None:
    """Único punto que depende del método de turno de texto del cliente Live."""
    await gemini.send_text(instruction)
