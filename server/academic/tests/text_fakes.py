"""Doble del modelo de texto: mismo contrato que TextTutor, sin red ni cuota IA."""
import asyncio
import threading


class FakeTextTutor:
    instances = []

    def __init__(self, *args, chunks=("Respuesta ", "escrita"), hold=None, fail=False):
        self.chunks, self.hold, self.fail = chunks, hold, fail
        self.release = threading.Event()
        self.questions = []
        self.history = []
        self.last_usage = {}
        self.closed = False
        self.args = args
        FakeTextTutor.instances.append(self)

    async def stream(self, question):
        self.questions.append(question)
        while self.hold and self.hold(question) and not self.release.is_set():
            await asyncio.sleep(0.01)
        for chunk in self.chunks:
            if self.fail:
                raise RuntimeError("boom-text-model")
            yield chunk

    def remember(self, question, answer):
        self.history.append((question, answer))

    async def close(self):
        self.closed = True


def factory(**options):
    """Devuelve un callable que sustituye a `academic.socket.TextTutor` y registra la instancia."""
    holder = {}

    def make(*args, **kwargs):
        holder["tutor"] = FakeTextTutor(*args, **options)
        return holder["tutor"]

    make.holder = holder
    return make
