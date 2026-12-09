"""The tutor shares the Live context optimization: capped source, sliding window."""
import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import gemini_client
from academic import curriculum

ACADEMIC = {
    'lessonCode': 'PAGE-88', 'sourceVersion': '1795017000',
    'source': {'kind': 'page', 'pageId': '88', 'title': 'Residuos', 'files': [], 'text': 'x'},
}


class SourceCapTest(unittest.TestCase):
    def test_short_source_is_untouched(self):
        self.assertIn('Separar en origen.', curriculum.academic_prompt(ACADEMIC, 'Separar en origen.'))
        self.assertNotIn('recortada', curriculum.academic_prompt(ACADEMIC, 'Separar en origen.'))

    def test_long_source_is_capped_at_paragraph_and_flagged(self):
        paragraphs = [f'Parrafo {i}: ' + 'a' * 90 for i in range(2000)]
        with patch.object(curriculum, 'SOURCE_MAX_CHARS', 5000):
            prompt = curriculum.academic_prompt(ACADEMIC, '\n'.join(paragraphs))
        body = prompt.split('versión 1795017000.\n', 1)[1]
        self.assertLessEqual(len(body), 5000 + 120)
        self.assertIn('Parrafo 0:', body)
        self.assertNotIn('Parrafo 1999:', body)
        self.assertTrue(body.endswith(curriculum._TRUNCATED_NOTE))
        self.assertTrue(body.split('\n')[-2].endswith('a' * 90))  # whole paragraph kept

    def test_persona_facts_unchanged_by_cap(self):
        prompt = curriculum.academic_prompt(ACADEMIC, 'corto')
        self.assertIn('máximo 90 palabras por turno', prompt)
        self.assertIn('No asignes notas', prompt)


class LiveConfigTest(unittest.TestCase):
    def test_gemini_client_imports_without_server_config(self):
        """The academic image ships gemini_client.py + prompt.py, not config.py."""
        import subprocess
        code = ("import sys, importlib.abc\n"
                "class Block(importlib.abc.MetaPathFinder):\n"
                "    def find_spec(self, name, path, target=None):\n"
                "        if name == 'config': raise ImportError('config.py is not in the academic image')\n"
                "sys.meta_path.insert(0, Block())\n"
                "import gemini_client; gemini_client.GeminiLiveClient(api_key='k')\n")
        server = str(Path(__file__).resolve().parents[2])
        subprocess.run([sys.executable, '-c', code], cwd=server, check=True,
                       env={'PATH': '', 'PYTHONPATH': server, 'HOME': '/nonexistent'})

    def test_tutor_session_uses_shared_sliding_window(self):
        sent = {}

        class Ctx:
            async def __aenter__(self_inner):
                return object()

        class Live:
            def connect(self_inner, model, config):
                sent['model'], sent['config'] = model, config
                return Ctx()

        client = gemini_client.GeminiLiveClient(api_key='k', model='m', voice='Zephyr')
        client.client = type('C', (), {'aio': type('A', (), {'live': Live()})()})()
        asyncio.run(client.connect(system_prompt='tutor prompt'))
        window = sent['config']['context_window_compression']
        self.assertEqual(window['trigger_tokens'], gemini_client.LIVE_COMPRESSION_TRIGGER_TOKENS)
        self.assertEqual(window['sliding_window']['target_tokens'], gemini_client.LIVE_COMPRESSION_TARGET_TOKENS)
        self.assertEqual(sent['config']['system_instruction']['parts'][0]['text'], 'tutor prompt')
        self.assertEqual(sent['model'], 'm')

    def test_switching_compression_off_keeps_default_window(self):
        with patch.object(gemini_client, 'LIVE_COMPRESSION_TRIGGER_TOKENS', 0):
            cfg = gemini_client.live_config('p')
        self.assertEqual(cfg['context_window_compression'], {'sliding_window': {}})


if __name__ == '__main__':
    unittest.main()
