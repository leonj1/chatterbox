import asyncio
import logging
import wave
from contextlib import suppress
from hashlib import sha256
from io import BytesIO
from secrets import compare_digest

from starlette.websockets import WebSocket, WebSocketDisconnect

from .qwen_protocol import MAX_AUDIO_BYTES, REFERENCE_CACHE_PROTOCOL, REFERENCE_MISS, RENDER_ERROR, pack_request
from .synthesis import SynthesisError

logger = logging.getLogger(__name__)
OFFLINE = "The Qwen GPU worker is offline. Try again once it reconnects."
RENDER_TIMEOUT = 20 * 60
MAX_REFERENCE_SECONDS = 30


def reference_excerpt(wav: bytes) -> bytes:
    with wave.open(BytesIO(wav), "rb") as source:
        frames = MAX_REFERENCE_SECONDS * source.getframerate()
        if source.getnframes() <= frames:
            return wav
        output = BytesIO()
        with wave.open(output, "wb") as excerpt:
            excerpt.setparams(source.getparams())
            excerpt.writeframes(source.readframes(frames))
        return output.getvalue()


class QwenConnection:
    def __init__(self, token: str):
        self.authorization = f"Bearer {token}".encode()
        self.socket: WebSocket | None = None
        self.connected = False
        self.cache_enabled = False
        self.result: asyncio.Future[bytes] | None = None
        self.pending_reference: bytes | None = None

    async def listen(self, socket: WebSocket) -> None:
        supplied = socket.headers.get("authorization", "").encode()
        if not compare_digest(supplied, self.authorization) or self.socket is not None:
            await socket.close(code=1008)
            return

        self.socket = socket
        try:
            self.cache_enabled = REFERENCE_CACHE_PROTOCOL in socket.scope.get("subprotocols", ())
            await socket.accept(subprotocol=REFERENCE_CACHE_PROTOCOL if self.cache_enabled else None)
            self.connected = True
            logger.info("Qwen GPU worker connected")
            while True:
                message = await socket.receive()
                if message["type"] == "websocket.disconnect":
                    break
                result = self.result
                if result is None or result.done():
                    await socket.close(code=1002)
                    break
                wav = message.get("bytes")
                if message.get("text") == REFERENCE_MISS and self.pending_reference is not None:
                    reference = self.pending_reference
                    self.pending_reference = None
                    await socket.send_bytes(reference)
                elif message.get("text") == RENDER_ERROR:
                    result.set_exception(SynthesisError("Qwen synthesis failed. Check the GPU worker log and retry."))
                elif wav and len(wav) <= MAX_AUDIO_BYTES and wav[:4] == b"RIFF" and wav[8:12] == b"WAVE":
                    result.set_result(wav)
                else:
                    await socket.close(code=1002)
                    break
        except (OSError, WebSocketDisconnect):
            pass
        finally:
            self.connected = False
            self.socket = None
            if self.result is not None and not self.result.done():
                self.result.set_exception(SynthesisError(OFFLINE))
            logger.info("Qwen GPU worker disconnected")

    async def render(self, text: str, reference: bytes) -> bytes:
        socket = self.socket
        if not self.connected or socket is None:
            raise SynthesisError(OFFLINE)
        try:
            excerpt = reference_excerpt(reference)
        except (wave.Error, EOFError) as exc:
            raise SynthesisError("Could not read the saved WAV reference. Upload the recording again.") from exc
        request = pack_request(text, sha256(excerpt).digest() if self.cache_enabled else excerpt)
        result = asyncio.get_running_loop().create_future()
        self.result = result
        self.pending_reference = excerpt if self.cache_enabled else None

        async def exchange() -> bytes:
            await socket.send_bytes(request)
            return await asyncio.shield(result)

        try:
            return await asyncio.wait_for(exchange(), RENDER_TIMEOUT)
        except asyncio.TimeoutError as exc:
            if self.socket is socket:
                self.connected = False
                with suppress(WebSocketDisconnect, OSError):
                    await socket.close(code=1011)
            raise SynthesisError("Qwen synthesis timed out. Try a shorter transcript.") from exc
        except (OSError, WebSocketDisconnect) as exc:
            raise SynthesisError(OFFLINE) from exc
        finally:
            self.result = None
            self.pending_reference = None
            if result.done():
                result.exception()
            else:
                result.cancel()
