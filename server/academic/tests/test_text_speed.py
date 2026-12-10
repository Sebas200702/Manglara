"""Respuestas escritas rápidas: razonamiento mínimo, modelo ligero para preguntas simples y caché de la fuente."""
import asyncio
import sys
import unittest
import unittest.mock
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from academic.text_answer import CACHE_MIN_CHARS, TextTutor, is_simple_question, thinking_config

BIG_PROMPT = "Fuente de la lección. " * (CACHE_MIN_CHARS // 20)


def tutor(chunks=("uno ", "dos"), prompt="PROMPT", fail_cached=False, cache_error=False, **options):
    calls = []

    async def fake_stream(**kwargs):
        calls.append(kwargs)
        if fail_cached and kwargs["config"].cached_content:
            raise RuntimeError("cache-expired")

        async def gen():
            for chunk in chunks:
                yield SimpleNamespace(text=chunk, usage_metadata=SimpleNamespace(
                    prompt_token_count=100, candidates_token_count=5, thoughts_token_count=None,
                    cached_content_token_count=60 if kwargs["config"].cached_content else None))
        return gen()

    client = MagicMock()
    client.aio.models.generate_content_stream = fake_stream
    client.aio.aclose = AsyncMock()
    if cache_error:
        client.aio.caches.create = AsyncMock(side_effect=RuntimeError("no-cache"))
    else:
        client.aio.caches.create = AsyncMock(return_value=SimpleNamespace(name="cachedContents/abc"))
    client.aio.caches.delete = AsyncMock()
    return TextTutor("k", "principal", prompt, client=client, **options), calls, client


async def answer(t, question):
    pieces = [piece async for piece in t.stream(question)]
    await asyncio.sleep(0)  # deja correr la creación de caché en segundo plano
    return pieces


class ThinkingTest(unittest.TestCase):
    def test_minimal_by_default_and_configurable(self):
        self.assertEqual(thinking_config(None).thinking_level.value, "MINIMAL")
        self.assertEqual(thinking_config("low").thinking_level.value, "LOW")
        self.assertEqual(thinking_config("invalido").thinking_level.value, "MINIMAL")
        self.assertIsNone(thinking_config("default"))

    def test_request_carries_thinking_config_and_token_usage(self):
        t, calls, _ = tutor(thinking_level="low")
        asyncio.run(answer(t, "hola"))
        self.assertEqual(calls[0]["config"].thinking_config.thinking_level.value, "LOW")
        self.assertEqual((t.last_usage["prompt"], t.last_usage["output"]), (100, 5))


class RoutingTest(unittest.TestCase):
    def test_simple_vs_complex_questions(self):
        for question in ("¿Qué es un manglar?", "¿Cuántas unidades tiene el curso?", "Definición de pregunta"):
            self.assertTrue(is_simple_question(question), question)
        for question in ("¿Por qué es importante la pregunta?", "Dame un ejemplo de mi trabajo diario",
                         "Resúmeme esta página en 3 ideas", "Compara dos tipos de preguntas",
                         "una pregunta larga con muchas palabras que supera el límite de doce palabras permitido"):
            self.assertFalse(is_simple_question(question), question)

    def test_lite_model_only_for_simple_questions_and_only_when_configured(self):
        t, calls, _ = tutor(lite_model="ligero")
        asyncio.run(answer(t, "¿Qué es un manglar?"))
        asyncio.run(answer(t, "Explica por qué importa el manglar"))
        self.assertEqual([c["model"] for c in calls], ["ligero", "principal"])
        t, calls, _ = tutor(lite_model="")
        asyncio.run(answer(t, "¿Qué es un manglar?"))
        self.assertEqual(calls[0]["model"], "principal")


class CacheTest(unittest.TestCase):
    def test_short_prompt_never_creates_a_cache(self):
        t, calls, client = tutor()
        asyncio.run(answer(t, "hola"))
        client.aio.caches.create.assert_not_awaited()

    def test_cache_is_created_in_background_then_used_without_system_prompt(self):
        t, calls, client = tutor(prompt=BIG_PROMPT)

        async def run():
            await answer(t, "primera")
            await asyncio.sleep(0.01)
            await answer(t, "segunda")
        asyncio.run(run())
        client.aio.caches.create.assert_awaited_once()
        self.assertEqual(client.aio.caches.create.await_args.kwargs["model"], "principal")
        self.assertEqual(calls[0]["config"].system_instruction, BIG_PROMPT)
        self.assertIsNone(calls[0]["config"].cached_content)
        self.assertEqual(calls[1]["config"].cached_content, "cachedContents/abc")
        self.assertIsNone(calls[1]["config"].system_instruction)
        self.assertEqual(t.last_usage["cachedTokens"], 60)

    def test_cache_creation_failure_is_silent(self):
        t, calls, _ = tutor(prompt=BIG_PROMPT, cache_error=True)

        async def run():
            await answer(t, "primera")
            await asyncio.sleep(0.01)
            return await answer(t, "segunda")
        self.assertEqual(asyncio.run(run()), ["uno ", "dos"])
        self.assertEqual(calls[1]["config"].system_instruction, BIG_PROMPT)

    def test_expired_cache_retries_with_full_prompt(self):
        t, calls, _ = tutor(prompt=BIG_PROMPT, fail_cached=True)

        async def run():
            await answer(t, "primera")
            await asyncio.sleep(0.01)
            return await answer(t, "segunda")
        self.assertEqual(asyncio.run(run()), ["uno ", "dos"])
        self.assertEqual(calls[-1]["config"].system_instruction, BIG_PROMPT)
        self.assertIsNone(calls[-1]["config"].cached_content)

    def test_close_deletes_the_cache(self):
        t, _, client = tutor(prompt=BIG_PROMPT)

        async def run():
            await answer(t, "primera")
            await asyncio.sleep(0.01)
            await t.close()
        asyncio.run(run())
        client.aio.caches.delete.assert_awaited_once_with(name="cachedContents/abc")


class FallbackTest(unittest.TestCase):
    def failing_then_ok(self, first_error):
        calls = []

        async def fake_stream(**kwargs):
            calls.append(kwargs["model"])
            if kwargs["model"] == "ligero":
                if first_error == "hang":
                    await asyncio.sleep(3600)
                raise RuntimeError("quota")

            async def gen():
                yield SimpleNamespace(text="ok", usage_metadata=None)
            return gen()
        client = MagicMock()
        client.aio.models.generate_content_stream = fake_stream
        return TextTutor("k", "principal", "P", client=client, lite_model="ligero"), calls

    def test_lite_failure_before_first_chunk_retries_on_main_model(self):
        t, calls = self.failing_then_ok("error")
        self.assertEqual(asyncio.run(answer(t, "¿Qué es un manglar?")), ["ok"])
        self.assertEqual(calls, ["ligero", "principal"])

    def test_silent_lite_model_times_out_and_retries_on_main_model(self):
        t, calls = self.failing_then_ok("hang")
        with unittest.mock.patch("academic.text_answer.FIRST_CHUNK_TIMEOUT", 0.05):
            self.assertEqual(asyncio.run(answer(t, "¿Qué es un manglar?")), ["ok"])
        self.assertEqual(calls, ["ligero", "principal"])

    def test_hung_main_model_falls_back_to_lite(self):
        calls = []

        async def fake_stream(**kwargs):
            calls.append(kwargs["model"])
            if kwargs["model"] == "principal":
                await asyncio.sleep(3600)

            async def gen():
                yield SimpleNamespace(text="ok", usage_metadata=None)
            return gen()
        client = MagicMock()
        client.aio.models.generate_content_stream = fake_stream
        t = TextTutor("k", "principal", "P", client=client, lite_model="ligero")
        with unittest.mock.patch("academic.text_answer.FIRST_CHUNK_TIMEOUT", 0.05):
            self.assertEqual(asyncio.run(answer(t, "Explica por qué importa el manglar")), ["ok"])
        self.assertEqual(calls, ["principal", "ligero"])
        with unittest.mock.patch("academic.text_answer.FIRST_CHUNK_TIMEOUT", 0.05):
            asyncio.run(answer(t, "Explica por qué importa el manglar"))
        self.assertEqual(calls, ["principal", "ligero", "ligero"])  # el modelo caído descansa

    def test_main_model_failure_is_raised(self):
        async def fake_stream(**kwargs):
            raise RuntimeError("boom")
        client = MagicMock()
        client.aio.models.generate_content_stream = fake_stream
        t = TextTutor("k", "principal", "P", client=client, lite_model="")
        with self.assertRaises(RuntimeError):
            asyncio.run(answer(t, "hola"))


class StreamingTest(unittest.TestCase):
    def test_each_model_chunk_is_yielded_before_the_next_is_produced(self):
        produced = []

        async def fake_stream(**kwargs):
            async def gen():
                for chunk in ("a", "b", "c"):
                    produced.append(chunk)
                    yield SimpleNamespace(text=chunk, usage_metadata=None)
            return gen()
        client = MagicMock()
        client.aio.models.generate_content_stream = fake_stream
        t = TextTutor("k", "m", "P", client=client)

        async def run():
            seen = []
            async for piece in t.stream("hola"):
                seen.append((piece, len(produced)))
            return seen
        self.assertEqual(asyncio.run(run()), [("a", 1), ("b", 2), ("c", 3)])


if __name__ == "__main__":
    unittest.main()
