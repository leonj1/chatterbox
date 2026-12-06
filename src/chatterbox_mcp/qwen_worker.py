import argparse
import asyncio
import logging
import os
from collections import OrderedDict
from hashlib import sha256
from io import BytesIO
from math import isfinite
from urllib.parse import urlsplit

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from .qwen_protocol import (
    MAX_AUDIO_BYTES,
    MAX_REQUEST_BYTES,
    MAX_VOICE_EXCERPT_SECONDS,
    REFERENCE_CACHE_PROTOCOL,
    REFERENCE_MISS,
    RENDER_ERROR,
    SIMILARITY_UNAVAILABLE,
    VOICE_SIMILARITY_PROTOCOL,
    WORKER_PATH,
    unpack_request,
)
from .reference import MAX_REFERENCE_BYTES
from .synthesis import transcript_chunks

logger = logging.getLogger(__name__)
MODEL_ID = "Qwen/Qwen3-TTS-12Hz-0.6B-Base"
MAX_CACHED_VOICES = 32


class QwenSynthesizer:
    def __init__(self):
        import torch
        from huggingface_hub import snapshot_download
        from qwen_tts import Qwen3TTSModel

        if not torch.cuda.is_available():
            raise RuntimeError("Qwen requires a CUDA-enabled PyTorch installation and an NVIDIA GPU.")
        self.model = Qwen3TTSModel.from_pretrained(
            snapshot_download(MODEL_ID), device_map="cuda:0", dtype=torch.bfloat16, attn_implementation="sdpa",
        )

    def prepare_reference(self, reference: bytes):
        import soundfile as sf

        with sf.SoundFile(BytesIO(reference)) as audio:
            samples = audio.read(dtype="float32", always_2d=True).mean(axis=1)
            return self.model.create_voice_clone_prompt(
                ref_audio=(samples, audio.samplerate), x_vector_only_mode=True,
            )

    def __call__(self, text: str, prompt) -> bytes:
        import numpy as np
        import soundfile as sf

        output = BytesIO()
        with sf.SoundFile(output, mode="w", samplerate=24_000, channels=1, format="WAV", subtype="PCM_16") as audio:
            for chunk in transcript_chunks(text):
                (samples,), rate = self.model.generate_voice_clone(
                    text=chunk, language="English", voice_clone_prompt=prompt,
                )
                if rate != audio.samplerate or not samples.size or not np.isfinite(samples).all():
                    raise ValueError("The model did not produce a valid waveform.")
                if output.tell() + 2 * samples.size > MAX_AUDIO_BYTES:
                    raise ValueError("The audio result is too large.")
                audio.write(samples)
        return output.getvalue()

    def voice_similarity(self, wav: bytes, prompt) -> int | None:
        import soundfile as sf
        import torch

        with sf.SoundFile(BytesIO(wav)) as audio:
            samples = audio.read(MAX_VOICE_EXCERPT_SECONDS * audio.samplerate, dtype="float32")
            if not samples.any():
                return None
            generated = self.model.model.extract_speaker_embedding(samples, audio.samplerate).float()
        reference = prompt[0].ref_spk_embedding.float()
        similarity = (torch.dot(reference, generated) / (reference.norm() * generated.norm())).item()
        if not isfinite(similarity):
            return None
        return round(100 * min(1.0, max(0.0, similarity)))


async def run_worker(url: str, token: str, render: QwenSynthesizer) -> None:
    prompts = OrderedDict()
    async for socket in connect(
        url, additional_headers={"Authorization": f"Bearer {token}"},
        subprotocols=[VOICE_SIMILARITY_PROTOCOL, REFERENCE_CACHE_PROTOCOL],
        max_size=MAX_REQUEST_BYTES, max_queue=1, compression=None, logger=logger,
    ):
        cache_enabled = socket.subprotocol is not None
        similarity_enabled = socket.subprotocol == VOICE_SIMILARITY_PROTOCOL
        logger.info("Connected to the synthesis service")
        try:
            async for message in socket:
                try:
                    score_voice = False
                    if similarity_enabled:
                        if not isinstance(message, bytes) or message[:1] not in (b"\x00", b"\x01"):
                            raise ValueError("Invalid voice similarity flag.")
                        score_voice = bool(message[0])
                        message = message[1:]
                    text, voice = unpack_request(message, cache_enabled=cache_enabled)
                except ValueError:
                    await socket.close(code=1002)
                    break
                digest = voice if cache_enabled else None
                prompt = prompts.get(digest)
                reference = voice
                if cache_enabled and prompt is None:
                    await socket.send(REFERENCE_MISS)
                    reference = await socket.recv()
                    if (not isinstance(reference, bytes) or not 1 <= len(reference) <= MAX_REFERENCE_BYTES
                            or sha256(reference).digest() != digest):
                        await socket.close(code=1002)
                        break
                try:
                    if prompt is None:
                        prompt = await asyncio.to_thread(render.prepare_reference, reference)
                    if digest is not None:
                        prompts[digest] = prompt
                        prompts.move_to_end(digest)
                        if len(prompts) > MAX_CACHED_VOICES:
                            prompts.popitem(last=False)
                    result = await asyncio.to_thread(render, text, prompt)
                except Exception as exc:
                    logger.error("Qwen synthesis failed (%s)", type(exc).__name__)
                    await socket.send(RENDER_ERROR)
                    continue
                if score_voice:
                    score = None
                    try:
                        score = await asyncio.to_thread(render.voice_similarity, result, prompt)
                    except Exception as exc:
                        logger.warning("Qwen voice similarity failed (%s)", type(exc).__name__)
                    result = bytes([SIMILARITY_UNAVAILABLE if score is None else score]) + result
                await socket.send(result)
        except ConnectionClosed:
            pass
        logger.info("Disconnected from the synthesis service")
        await asyncio.sleep(1)


def worker_url(value: str) -> str:
    url = urlsplit(value)
    if url.scheme != "wss" and not (url.scheme == "ws" and url.hostname in ("localhost", "127.0.0.1", "::1")):
        raise argparse.ArgumentTypeError("Use wss:// for Railway or ws:// for loopback testing.")
    if not url.hostname or url.username is not None or url.path != WORKER_PATH or url.query or url.fragment:
        raise argparse.ArgumentTypeError(f"Use a WebSocket URL ending in {WORKER_PATH}.")
    return value


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve Qwen3-TTS requests on a local NVIDIA GPU.")
    parser.add_argument("--url", type=worker_url, default=os.getenv("QWEN_WORKER_URL"), help="Railway worker URL")
    args = parser.parse_args()
    token = os.getenv("QWEN_WORKER_TOKEN")
    if not args.url or not token:
        parser.error("Set QWEN_WORKER_URL and QWEN_WORKER_TOKEN.")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logger.info("Loading %s on CUDA", MODEL_ID)
    render = QwenSynthesizer()
    try:
        asyncio.run(run_worker(args.url, token, render))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
