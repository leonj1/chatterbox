import asyncio
import logging
import re
import wave
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from uuid import UUID

from .reference import ReferenceStore

logger = logging.getLogger(__name__)
MODEL_CHUNK_CHARACTERS = 300
SENTENCE_BREAK = re.compile(r"""[.!?]["'”’)]*(?=\s)|(?=\n)""")


def transcript_chunks(text: str) -> Iterator[str]:
    # Bound each model call, including long transcripts without punctuation.
    while len(text) > MODEL_CHUNK_CHARACTERS:
        window = text[:MODEL_CHUNK_CHARACTERS + 1]
        sentence_end = max(
            (match.end() for match in SENTENCE_BREAK.finditer(window)
             if 0 < match.end() <= MODEL_CHUNK_CHARACTERS),
            default=0,
        )
        word_end = max((match.start() for match in re.finditer(r"\s+", window)), default=0)
        end = sentence_end or word_end or MODEL_CHUNK_CHARACTERS
        yield text[:end].rstrip()
        text = text[end:].lstrip()
    if text:
        yield text


class SynthesisError(Exception):
    pass


class VoiceNotFound(SynthesisError):
    pass


class SynthesisWorker:
    def __init__(self, reference: ReferenceStore, render: Callable[[str, Path], bytes], capacity: int):
        self.reference = reference
        self.render = render
        self.capacity = capacity
        self.pending = 0
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="chatterbox")

    async def synthesize(self, text: str, voice_id: UUID | None = None) -> bytes:
        job, future = await self.submit(text, voice_id)
        try:
            return await asyncio.shield(future)
        except asyncio.CancelledError:
            # A queued call can be skipped, but a running call still owns its slot.
            job.cancel()
            raise

    async def submit(self, text: str, voice_id: UUID | None = None) -> tuple[Future[bytes], asyncio.Future[bytes]]:
        if self.pending >= self.capacity:
            raise SynthesisError("The synthesis queue is full. Retry when a request finishes.")
        self.pending += 1
        try:
            reference = await asyncio.to_thread(self._read_reference, voice_id)
            job = self.executor.submit(self._render, text, reference)
        except BaseException:
            self.pending -= 1
            raise
        future = asyncio.wrap_future(job)
        future.add_done_callback(self._finished)
        return job, future

    def _finished(self, future: asyncio.Future) -> None:
        self.pending -= 1
        if not future.cancelled():
            future.exception()  # Retrieve errors even if the client disconnected.

    def _read_reference(self, voice_id: UUID | None) -> bytes:
        try:
            return self.reference.read(voice_id)
        except FileNotFoundError as exc:
            if voice_id is not None:
                raise VoiceNotFound("The selected voice is no longer available. Choose another voice.") from exc
            raise SynthesisError("Upload a reference recording on the landing page (/) before synthesizing.") from exc
        except OSError as exc:
            logger.error("Reference storage failed (%s)", type(exc).__name__)
            raise SynthesisError("Could not read the reference recording. Check the service data directory.") from exc

    def _render(self, text: str, reference: bytes) -> bytes:
        try:
            with self.reference.snapshot(reference) as path:
                try:
                    return self.render(text, path)
                except Exception as exc:
                    logger.error("Speech synthesis failed (%s)", type(exc).__name__)
                    raise SynthesisError(
                        "Speech synthesis failed. Check the model cache, device, and reference audio, then retry."
                    ) from exc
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

        output = BytesIO()
        try:
            with torch.inference_mode(), wave.open(output, "wb") as audio:
                audio.setnchannels(1)
                audio.setsampwidth(2)
                audio.setframerate(self.model.sr)
                self.model.prepare_conditionals(str(reference))
                for chunk in transcript_chunks(text):
                    samples = self.model.generate(chunk)
                    if not samples.numel() or not torch.isfinite(samples).all():
                        raise ValueError("The model did not produce a valid waveform.")
                    pcm = samples.detach().clamp(-1.0, 1.0).mul(32767).round().to(torch.int16)
                    audio.writeframesraw(pcm.cpu().numpy().astype("<i2", copy=False).tobytes())
        finally:
            self.model.conds = None
        return output.getvalue()


class OmniVoiceSynthesizer:
    def __init__(self, device: str):
        self.device = device
        self.model = None

    def __call__(self, text: str, reference: Path) -> bytes:
        import numpy as np
        import soundfile as sf
        import torch
        from omnivoice import OmniVoice

        if self.model is None:
            self.model = OmniVoice.from_pretrained(
                "k2-fsa/OmniVoice",
                device_map=self.device,
                dtype=torch.float32 if self.device == "cpu" else torch.float16,
                load_asr=True,
            )

        output = BytesIO()
        with torch.inference_mode(), sf.SoundFile(
            output, mode="w", samplerate=self.model.sampling_rate, channels=1,
            format="WAV", subtype="PCM_16",
        ) as audio:
            prompt = self.model.create_voice_clone_prompt(str(reference))
            for chunk in transcript_chunks(text):
                samples, = self.model.generate(text=chunk, voice_clone_prompt=prompt)
                if not samples.size or not np.isfinite(samples).all():
                    raise ValueError("The model did not produce a valid waveform.")
                audio.write(samples)
        return output.getvalue()
