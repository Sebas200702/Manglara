"""Mide cuántos tokens pesa lo que Gemini Live cobra en CADA turno.

Uso (desde la raíz del repo, con el venv del server):
    server\\.venv\\Scripts\\python.exe scripts\\measure_context.py
    server\\.venv\\Scripts\\python.exe scripts\\measure_context.py --baseline HEAD

Cuenta, con `count_tokens` de la API:
  - la instrucción de sistema base (prompt.py),
  - el conocimiento precargado (digestos activos, si la base responde),
  - una inyección típica de RAG y los recordatorios.
Con --baseline <rev> compara contra el prompt.py de esa revisión de git.
"""

import argparse
import asyncio
import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))


def load_prompt_module(path: Path):
    spec = importlib.util.spec_from_file_location(f"prompt_{path.stem}_{id(path)}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline", help="revisión git con el prompt.py de comparación")
    args = ap.parse_args()

    from google import genai
    from config import GEMINI_API_KEY

    client = genai.Client(api_key=GEMINI_API_KEY)

    async def tokens(text: str) -> int:
        r = await client.aio.models.count_tokens(model="models/gemini-2.5-flash", contents=text)
        return r.total_tokens

    knowledge = ""
    try:
        from db import list_active_documents
        from pdf.digest import build_knowledge_context

        docs = await list_active_documents()
        knowledge = await build_knowledge_context([d["id"] for d in docs])
    except Exception as e:  # sin base: solo se mide el prompt
        print(f"(sin conocimiento precargado: {str(e)[:120]})")

    current = load_prompt_module(ROOT / "server" / "prompt.py")
    rows = [("actual", current)]
    if args.baseline:
        src = subprocess.run(
            ["git", "show", f"{args.baseline}:server/prompt.py"],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True,
        ).stdout
        tmp = Path(tempfile.mkdtemp()) / "prompt_baseline.py"
        tmp.write_text(src, encoding="utf-8")
        rows.insert(0, (f"base {args.baseline}", load_prompt_module(tmp)))

    print(f"{'versión':<16}{'prompt chars':>14}{'prompt tok':>12}{'+ conocimiento tok':>20}")
    for label, mod in rows:
        base = mod.SYSTEM_PROMPT
        full = mod.build_system_prompt(knowledge)
        print(f"{label:<16}{len(base):>14}{await tokens(base):>12}{await tokens(full):>20}")
    print(f"\nconocimiento precargado: {len(knowledge)} chars, {await tokens(knowledge) if knowledge else 0} tok")
    print(f"LANGUAGE_REMINDER: {await tokens(current.LANGUAGE_REMINDER)} tok · CONTEXT_NOTE: {await tokens(current.CONTEXT_NOTE)} tok")


asyncio.run(main())
