import socket
import wave
from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic, sleep

import httpx
import uvicorn

from chatterbox_mcp.server import create_app

QWEN_TOKEN = "qwen-test-worker-token"


def pcm_wav(sample: int, seconds: int, rate: int = 8_000) -> bytes:
    output = BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        audio.writeframes(sample.to_bytes(2, "little", signed=True) * (seconds * rate))
    return output.getvalue()


class Renderer:
    def __init__(self):
        self.calls = []
        self.fail = False
        self.block = False
        self.started = Event()
        self.release = Event()

    def __call__(self, text: str, reference: Path) -> bytes:
        start = reference.read_bytes()
        self.started.set()
        if self.block and not self.release.wait(10):
            raise TimeoutError("Test did not release the renderer")
        self.calls.append((text, start, reference.read_bytes()))
        if self.fail:
            raise RuntimeError("Test model unavailable")
        return pcm_wav(1024, 1, 24_000)


class Service:
    def __init__(self, directory: Path, renderer: Renderer, qwen_worker_token: str | None):
        self.directory = directory
        self.renderer = renderer
        self.capacity = 1
        self.qwen_worker_token = qwen_worker_token

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.renderer.release.set()
        self.stop()

    def start(self):
        self.socket = socket.socket()
        self.socket.bind(("127.0.0.1", 0))
        port = self.socket.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}"
        self.http = httpx.Client(base_url=self.url, timeout=10)
        app = create_app(
            self.directory, port=port, render=self.renderer, capacity=self.capacity,
            qwen_worker_token=self.qwen_worker_token,
        )
        self.server = uvicorn.Server(uvicorn.Config(app, log_level="error", ws="websockets"))
        self.thread = Thread(target=self.server.run, kwargs={"sockets": [self.socket]}, daemon=True)
        self.thread.start()
        deadline = monotonic() + 5
        while not self.server.started:
            if not self.thread.is_alive() or monotonic() > deadline:
                self.stop()
                raise RuntimeError("Test HTTP server failed to start")
            sleep(0.01)

    def stop(self):
        self.server.should_exit = True
        self.thread.join(timeout=12)
        self.socket.close()
        self.http.close()
        assert not self.thread.is_alive(), "Test HTTP server did not stop"


def before_scenario(context, scenario):
    resources = ExitStack()
    context.add_cleanup(resources.close)
    directory = Path(resources.enter_context(TemporaryDirectory()))
    context.renderer = Renderer()
    qwen_token = QWEN_TOKEN if "qwen" in scenario.effective_tags else None
    context.service = resources.enter_context(Service(directory, context.renderer, qwen_token))
    context.voice_ids = {}
    context.playground_voice = None
    context.generated_wav = pcm_wav(1024, 1, 24_000)
    context.recordings = {
        "first": pcm_wav(512, 6),
        "second": pcm_wav(1024, 7),
        "5-second": pcm_wav(512, 5),
        "75-second": pcm_wav(512, 75),
    }
    context.invalid_recordings = {
        "malformed": b"Not a WAVE file",
        "empty": pcm_wav(512, 0),
        "truncated": context.recordings["first"][:-100],
        "oversized": b"x" * (10 * 1024 * 1024 + 1),
    }
