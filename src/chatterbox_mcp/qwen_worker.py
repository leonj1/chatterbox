import argparse
import asyncio
import logging
import os
from io import BytesIO
from urllib.parse import urlsplit

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from .qwen_protocol import MAX_AUDIO_BYTES, MAX_REQUEST_BYTES, RENDER_ERROR, WORKER_PATH, unpack_request
from .synthesis import transcript_chunks

logger = logging.getLogger(__name__)
MODEL_ID = "Qwen/Qwen3-TTS-12Hz-0.6B-Base"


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

    def __call__(self, text: str, reference: bytes) -> bytes:
        import numpy as np
        import soundfile as sf

        with sf.SoundFile(BytesIO(reference)) as audio:
            samples = audio.read(dtype="float32", always_2d=True).mean(axis=1)
            prompt = self.model.create_voice_clone_prompt(
                ref_audio=(samples, audio.samplerate), x_vector_only_mode=True,
            )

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


async def run_worker(url: str, token: str, render: QwenSynthesizer) -> None:
    async for socket in connect(
        url, additional_headers={"Authorization": f"Bearer {token}"},
        max_size=MAX_REQUEST_BYTES, max_queue=1, compression=None, logger=logger,
    ):
        logger.info("Connected to the synthesis service")
        try:
            async for message in socket:
                try:
                    text, reference = unpack_request(message)
                except ValueError:
                    await socket.close(code=1002)
                    break
                try:
                    result = await asyncio.to_thread(render, text, reference)
                except Exception as exc:
                    logger.error("Qwen synthesis failed (%s)", type(exc).__name__)
                    result = RENDER_ERROR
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
