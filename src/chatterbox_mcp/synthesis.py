import asyncio
import logging
import re
import wave
from collections.abc import Awaitable, Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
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


@dataclass(frozen=True)
class SynthesisResult:
    wav: bytes
    voice_similarity: int | None = None


class SynthesisWorker:
    def __init__(
        self,
        reference: ReferenceStore,
        render: Callable[[str, Path], bytes],
        capacity: int,
        *,
        render_remote: Callable[[str, bytes, bool], Awaitable[SynthesisResult]] | None = None,
    ):
        self.reference = reference
        self.render = render
        self.render_remote = render_remote
        self.capacity = capacity
        self.pending = 0
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="chatterbox")
        self.lock = asyncio.Lock()
        self.jobs: set[asyncio.Task[SynthesisResult]] = set()
        self.active: asyncio.Task | None = None

    async def synthesize(self, text: str, voice_id: UUID | None = None) -> bytes:
        job = await self.submit(text, voice_id)
        try:
            result = await asyncio.shield(job)
            return result.wav
        except asyncio.CancelledError:
            # A queued call can be skipped, but a running call still owns its slot.
            if job is not self.active:
                job.cancel()
            raise

    async def submit(
        self, text: str, voice_id: UUID | None = None, *, score_voice: bool = False,
    ) -> asyncio.Task[SynthesisResult]:
        if self.pending >= self.capacity:
            raise SynthesisError("The synthesis queue is full. Retry when a request finishes.")
        self.pending += 1
        try:
            reference = await asyncio.to_thread(self._read_reference, voice_id)
        except BaseException:
            self.pending -= 1
            raise
        job = asyncio.create_task(self._run(text, reference, score_voice))
        self.jobs.add(job)
        job.add_done_callback(self._finished)
        return job

    async def _run(self, text: str, reference: bytes, score_voice: bool) -> SynthesisResult:
        async with self.lock:
            self.active = asyncio.current_task()
            try:
                if self.render_remote is not None:
                    return await self.render_remote(text, reference, score_voice)
                wav = await asyncio.get_running_loop().run_in_executor(self.executor, self._render, text, reference)
                return SynthesisResult(wav)
            finally:
                self.active = None

    def _finished(self, future: asyncio.Task[SynthesisResult]) -> None:
        self.jobs.discard(future)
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

    async def close(self) -> None:
        for job in self.jobs:
            job.cancel()
        await asyncio.gather(*self.jobs, return_exceptions=True)
        await asyncio.to_thread(self.executor.shutdown, cancel_futures=True)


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
