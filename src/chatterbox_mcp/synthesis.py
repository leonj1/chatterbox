import asyncio
import logging
import wave
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

from .reference import ReferenceStore

logger = logging.getLogger(__name__)


class SynthesisError(Exception):
    pass


class SynthesisWorker:
    def __init__(self, reference: ReferenceStore, render: Callable[[str, Path], bytes], capacity: int):
        self.reference = reference
        self.render = render
        self.capacity = capacity
        self.pending = 0
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="chatterbox")

    async def synthesize(self, text: str) -> bytes:
        if self.pending >= self.capacity:
            raise SynthesisError("The synthesis queue is full. Retry when a request finishes.")
        self.pending += 1
        job = self.executor.submit(self._render, text)
        future = asyncio.wrap_future(job)
        future.add_done_callback(self._finished)
        try:
            return await asyncio.shield(future)
        except asyncio.CancelledError:
            # A queued call can be skipped, but a running call still owns its slot.
            job.cancel()
            raise

    def _finished(self, future: asyncio.Future) -> None:
        self.pending -= 1
        if not future.cancelled():
            future.exception()  # Retrieve errors even if the client disconnected.

    def _render(self, text: str) -> bytes:
        try:
            with self.reference.snapshot() as path:
                try:
                    return self.render(text, path)
                except Exception as exc:
                    logger.error("Speech synthesis failed (%s)", type(exc).__name__)
                    raise SynthesisError(
                        "Speech synthesis failed. Check the model cache, device, and reference audio, then retry."
                    ) from exc
        except FileNotFoundError as exc:
            raise SynthesisError("Upload a reference WAV on the landing page (/) before synthesizing.") from exc
        except OSError as exc:
            logger.error("Reference storage failed (%s)", type(exc).__name__)
            raise SynthesisError("Could not read the reference recording. Check the service data directory.") from exc

    def close(self) -> None:
        self.executor.shutdown(cancel_futures=True)


class ChatterboxSynthesizer:
    def __init__(self, model: str, device: str):
        self.nano = model == "nano"
        self.device = device
        self.model = None

    def __call__(self, text: str, reference: Path) -> bytes:
        import torch
        from chatterbox.tts_turbo import ChatterboxTurboTTS

        if self.model is None:
            self.model = ChatterboxTurboTTS.from_pretrained(self.device, nano=self.nano)

        with torch.inference_mode():
            samples = self.model.generate(text, audio_prompt_path=str(reference))
        if not samples.numel() or not torch.isfinite(samples).all():
            raise ValueError("The model did not produce a valid waveform.")
        pcm = samples.detach().clamp(-1.0, 1.0).mul(32767).round().to(torch.int16)
        output = BytesIO()
        with wave.open(output, "wb") as audio:
            audio.setnchannels(1)
            audio.setsampwidth(2)
            audio.setframerate(self.model.sr)
            audio.writeframes(pcm.cpu().numpy().astype("<i2", copy=False).tobytes())
        return output.getvalue()
