import argparse
import asyncio
import base64
import logging
import os
from collections.abc import Callable
from contextlib import asynccontextmanager
from importlib.util import find_spec
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import uvicorn
from anyio import to_thread
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecurityMiddleware, TransportSecuritySettings
from mcp.types import AudioContent
from starlette.applications import Starlette
from starlette.datastructures import MutableHeaders
from starlette.requests import HTTPConnection, Request
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles

from .qwen_connection import QwenConnection
from .qwen_protocol import MAX_AUDIO_BYTES, MAX_PLAYGROUND_CHARACTERS, MAX_TRANSCRIPT_BYTES, WORKER_PATH
from .reference import (
    MAX_REFERENCE_BYTES,
    REFERENCE_MEDIA_TYPES,
    WAV_MEDIA_TYPE,
    InvalidReference,
    ReferenceDecoderUnavailable,
    ReferenceStore,
    ReferenceTooLarge,
    Voice,
)
from .synthesis import (
    ChatterboxSynthesizer,
    OmniVoiceSynthesizer,
    SynthesisError,
    SynthesisResult,
    SynthesisWorker,
    VoiceNotFound,
)

WEB_ROOT = Path(__file__).with_name("web")
AUDIO_HEADERS = {"X-Content-Type-Options": "nosniff"}
MAX_MCP_CHARACTERS = 300
SPEECH_RESULT_TTL = 300
logger = logging.getLogger(__name__)


def normalize_transcript(text: str, limit: int) -> str:
    text = text.strip()
    if not 1 <= len(text) <= limit:
        raise ValueError(f"Pass a transcript with 1–{limit:,} characters after trimming whitespace.")
    return text


class RequestPolicy:
    def __init__(self, app, settings: TransportSecuritySettings):
        self.app = app
        self.security = TransportSecurityMiddleware(settings)

    async def __call__(self, scope, receive, send):
        async def send_no_store(message):
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        if scope["type"] == "http":
            connection = HTTPConnection(scope)
            rejection = await self.security.validate_request(connection)
            if rejection is not None:
                await rejection(scope, receive, send_no_store)
                return
        await self.app(scope, receive, send_no_store)


def create_app(
    data_dir: Path,
    *,
    port: int = 8000,
    allowed_origins: tuple[str, ...] = (),
    render: Callable[[str, Path], bytes] | None = None,
    capacity: int = 4,
    qwen_worker_token: str | None = None,
) -> Starlette:
    reference = ReferenceStore(data_dir)
    qwen = QwenConnection(qwen_worker_token) if qwen_worker_token else None
    worker = SynthesisWorker(
        reference, render or OmniVoiceSynthesizer("cpu"), capacity,
        render_remote=qwen.render if qwen else None,
    )
    speech_job_headers = {**AUDIO_HEADERS, "X-Speech-Engine": "qwen3-tts-gpu"} if qwen else AUDIO_HEADERS
    speech_jobs: dict[UUID, asyncio.Task[SynthesisResult]] = {}
    hosts = [f"{host}:{port}" for host in ("127.0.0.1", "localhost", "[::1]")]
    if port == 80:
        hosts = ["127.0.0.1", "localhost", "[::1]"] + hosts
    security = TransportSecuritySettings(
        allowed_hosts=hosts + [urlsplit(origin).netloc for origin in allowed_origins],
        allowed_origins=[f"http://{host}" for host in hosts] + list(allowed_origins),
    )
    mcp = FastMCP(
        "Chatterbox",
        instructions="Upload a WAV or M4A reference recording at /, then call synthesize_speech with your transcript.",
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=False,  # Stream keep-alives while CPU synthesis runs.
        transport_security=security,
        max_request_body_size=32 * 1024,
    )

    @mcp.tool(structured_output=False)
    async def synthesize_speech(text: str) -> AudioContent:
        """Speak an English transcript of 1–300 characters using the most recently saved reference recording."""
        try:
            wav = await worker.synthesize(normalize_transcript(text, MAX_MCP_CHARACTERS))
        except (ValueError, SynthesisError) as exc:
            raise ToolError(str(exc)) from exc
        return AudioContent(type="audio", mimeType="audio/wav", data=base64.b64encode(wav).decode("ascii"))

    async def read_transcript(request: Request) -> str | Response:
        media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if media_type != "text/plain":
            return audio_error("Send the transcript as UTF-8 plain text.", 415)

        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_TRANSCRIPT_BYTES:
                return audio_error("The transcript request is too large.", 413)
            body.extend(chunk)
        try:
            return normalize_transcript(body.decode("utf-8"), MAX_PLAYGROUND_CHARACTERS)
        except UnicodeDecodeError:
            return audio_error("Send the transcript as UTF-8 plain text.", 422)
        except ValueError as exc:
            return audio_error(str(exc), 422)

    async def generate_speech(request: Request) -> Response:
        text = await read_transcript(request)
        if isinstance(text, Response):
            return text
        try:
            wav = await worker.synthesize(text, selected_voice(request))
        except ValueError:
            return audio_error("Choose a saved voice ID.", 422)
        except VoiceNotFound as exc:
            return audio_error(str(exc), 404)
        except SynthesisError as exc:
            return audio_error(str(exc), 503)
        return Response(wav, media_type="audio/wav", headers=AUDIO_HEADERS)

    async def start_speech_job(request: Request) -> Response:
        text = await read_transcript(request)
        if isinstance(text, Response):
            return text
        try:
            job = await worker.submit(text, selected_voice(request), score_voice=True)
        except ValueError:
            return audio_error("Choose a saved voice ID.", 422)
        except VoiceNotFound as exc:
            return audio_error(str(exc), 404)
        except SynthesisError as exc:
            return audio_error(str(exc), 503)

        # Bound completed results awaiting their first download.
        if len(speech_jobs) >= 2 * capacity:
            finished_id = next(key for key, existing in speech_jobs.items() if existing.done())
            del speech_jobs[finished_id]

        job_id = uuid4()
        speech_jobs[job_id] = job

        def expire_result(finished: asyncio.Future[SynthesisResult]) -> None:
            if job_id in speech_jobs:
                finished.get_loop().call_later(SPEECH_RESULT_TTL, speech_jobs.pop, job_id, None)

        job.add_done_callback(expire_result)
        return Response(
            status_code=202,
            headers={**speech_job_headers, "Location": f"/speech/jobs/{job_id}"},
        )

    async def get_speech_job(request: Request) -> Response:
        job_id = request.path_params["job_id"]
        job = speech_jobs.get(job_id)
        if job is None:
            return audio_error("This audio result is no longer available. Generate it again.", 404)
        if not job.done():
            return Response(status_code=202, headers=AUDIO_HEADERS)
        if request.method == "GET":
            del speech_jobs[job_id]
        try:
            result = job.result()
        except SynthesisError as exc:
            return audio_error(str(exc), 503)
        headers = speech_job_headers
        if result.voice_similarity is not None:
            headers = {**headers, "X-Voice-Similarity": str(result.voice_similarity)}
        return Response(result.wav, media_type="audio/wav", headers=headers)

    async def healthcheck(request: Request) -> Response:
        headers = {"X-Qwen-Worker": "connected" if qwen.connected else "offline"} if qwen else None
        return PlainTextResponse("ok", headers=headers)

    async def landing_page(request: Request) -> Response:
        return FileResponse(
            WEB_ROOT / "index.html",
            headers={
                "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
                "connect-src 'self'; media-src blob:; base-uri 'none'; form-action 'none'",
                "X-Content-Type-Options": "nosniff",
            },
        )

    async def manage_voices(request: Request) -> Response:
        if request.method in ("GET", "HEAD"):
            try:
                voices = await to_thread.run_sync(reference.list)
                return JSONResponse([voice_details(voice) for voice in voices], headers=AUDIO_HEADERS)
            except OSError as exc:
                return storage_error(exc)
        return await upload_voice(request)

    async def manage_reference(request: Request) -> Response:
        if request.method == "PUT":
            return await upload_voice(request)
        voice_id = request.path_params.get("voice_id")
        try:
            if request.method in ("GET", "HEAD"):
                wav = await to_thread.run_sync(reference.read, voice_id)
                return Response(wav, media_type="audio/wav", headers=AUDIO_HEADERS)

            await to_thread.run_sync(reference.remove, voice_id)
            return Response(status_code=204, headers=AUDIO_HEADERS)
        except FileNotFoundError:
            if request.method == "DELETE" and voice_id is None:
                return Response(status_code=204, headers=AUDIO_HEADERS)
            return audio_error("The reference recording is no longer available.", 404)
        except OSError as exc:
            return storage_error(exc)

    async def upload_voice(request: Request) -> Response:
        try:
            media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if media_type not in REFERENCE_MEDIA_TYPES:
                return audio_error("Send a WAV (audio/wav) or M4A (audio/mp4) file.", 415)

            body = bytearray()
            async for chunk in request.stream():
                if len(body) + len(chunk) > MAX_REFERENCE_BYTES:
                    raise ReferenceTooLarge()
                body.extend(chunk)
            name = request.query_params.get("name", "")
            voice = await to_thread.run_sync(reference.add, body, media_type, name)
            if request.method == "PUT":
                return Response(status_code=204, headers=AUDIO_HEADERS)
            return JSONResponse(voice_details(voice), status_code=201, headers=AUDIO_HEADERS)
        except ReferenceTooLarge as exc:
            return audio_error(str(exc), 413)
        except ReferenceDecoderUnavailable as exc:
            return audio_error(str(exc), 503)
        except InvalidReference as exc:
            logger.warning("Reference upload rejected (%s, %d bytes): %s", media_type, len(body), exc)
            return audio_error(str(exc), 422)
        except OSError as exc:
            return storage_error(exc)

    mcp_app = mcp.streamable_http_app()

    @asynccontextmanager
    async def lifespan(app: Starlette):
        try:
            async with mcp.session_manager.run():
                yield
        finally:
            await worker.close()

    worker_routes = [WebSocketRoute(WORKER_PATH, qwen.listen)] if qwen else []
    app = Starlette(
        routes=[
            Route("/", landing_page),
            Route("/healthz", healthcheck),
            Route("/reference", manage_reference, methods=["GET", "PUT", "DELETE"]),
            Route("/voices", manage_voices, methods=["GET", "POST"]),
            Route("/voices/{voice_id:uuid}", manage_reference, methods=["GET", "DELETE"]),
            Route("/speech", generate_speech, methods=["POST"]),
            Route("/speech/jobs", start_speech_job, methods=["POST"]),
            Route("/speech/jobs/{job_id:uuid}", get_speech_job, methods=["GET"]),
            *worker_routes,
            Mount("/static", app=StaticFiles(directory=WEB_ROOT)),
            Mount("/", app=mcp_app),
        ],
        lifespan=lifespan,
    )
    app.add_middleware(RequestPolicy, settings=security)
    return app


def audio_error(message: str, status: int) -> Response:
    return PlainTextResponse(message, status_code=status, headers=AUDIO_HEADERS)


def selected_voice(request: Request) -> UUID | None:
    voice_id = request.query_params.get("voice")
    return UUID(voice_id) if voice_id is not None else None


def voice_details(voice: Voice) -> dict[str, str]:
    return {"id": str(voice.id), "name": voice.name}


def storage_error(exc: OSError) -> Response:
    logger.error("Reference storage failed (%s)", type(exc).__name__)
    return audio_error("Reference storage is unavailable. Check the service data directory.", 500)


def http_origin(value: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or value != f"{parsed.scheme}://{parsed.netloc}":
        raise argparse.ArgumentTypeError("Use an HTTP(S) origin without a path, such as https://voice.example.com")
    try:
        parsed.port
    except ValueError as exc:
        raise argparse.ArgumentTypeError("The origin has an invalid port.") from exc
    if parsed.username is not None or "*" in parsed.netloc:
        raise argparse.ArgumentTypeError("Use an exact origin without credentials or wildcards.")
    return value


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve the Chatterbox reference upload page and MCP endpoint.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--data-dir", type=Path, default=Path(".chatterbox-mcp"))
    parser.add_argument("--initial-reference", type=Path, help="Load this WAV or M4A if no recording is saved")
    parser.add_argument("--model", choices=["qwen", "omnivoice", "nano", "turbo"], default="omnivoice",
                        help="Speech engine (default: %(default)s)")
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    parser.add_argument("--origin", type=http_origin, action="append", default=[], help="Allow this reverse proxy origin")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if args.model == "omnivoice" and find_spec("omnivoice") is None:
        parser.error("Install or update the server dependencies with pip install -e '.[mcp]'.")
    qwen_worker_token = os.getenv("QWEN_WORKER_TOKEN") if args.model == "qwen" else None
    if args.model == "qwen" and not qwen_worker_token:
        parser.error("Set QWEN_WORKER_TOKEN to the same secret as the GPU worker.")

    try:
        reference = ReferenceStore(args.data_dir)
        if args.initial_reference and not reference.list():
            media_type = "audio/mp4" if args.initial_reference.suffix.lower() == ".m4a" else WAV_MEDIA_TYPE
            with args.initial_reference.open("rb") as audio:
                reference.add(audio.read(MAX_REFERENCE_BYTES + 1), media_type, args.initial_reference.name)
    except (OSError, InvalidReference) as exc:
        parser.error(str(exc))

    if args.model == "qwen":
        render = None
    elif args.model == "omnivoice":
        render = OmniVoiceSynthesizer(args.device)
    else:
        render = ChatterboxSynthesizer(args.model, args.device)
    app = create_app(
        args.data_dir,
        port=args.port,
        allowed_origins=tuple(args.origin),
        render=render,
        qwen_worker_token=qwen_worker_token,
    )
    uvicorn.run(
        app, host=args.host, port=args.port, workers=1, access_log=False,
        ws="websockets", ws_max_size=MAX_AUDIO_BYTES + 1, ws_max_queue=1, ws_per_message_deflate=False,
    )


if __name__ == "__main__":
    main()
