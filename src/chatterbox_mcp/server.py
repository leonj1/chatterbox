import argparse
import base64
import logging
from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from anyio import to_thread
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecurityMiddleware, TransportSecuritySettings
from mcp.types import AudioContent
from starlette.applications import Starlette
from starlette.requests import HTTPConnection, Request
from starlette.responses import FileResponse, PlainTextResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from .reference import MAX_REFERENCE_BYTES, InvalidReference, ReferenceStore, ReferenceTooLarge
from .synthesis import ChatterboxSynthesizer, SynthesisError, SynthesisWorker

WEB_ROOT = Path(__file__).with_name("web")
AUDIO_HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
MAX_TRANSCRIPT_BYTES = 4096
logger = logging.getLogger(__name__)


def normalize_transcript(text: str) -> str:
    text = text.strip()
    if not 1 <= len(text) <= 300:
        raise ValueError("Pass a transcript with 1–300 characters after trimming whitespace.")
    return text


class CheckRequestOrigin:
    def __init__(self, app, settings: TransportSecuritySettings):
        self.app = app
        self.security = TransportSecurityMiddleware(settings)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            rejection = await self.security.validate_request(HTTPConnection(scope))
            if rejection is not None:
                await rejection(scope, receive, send)
                return
        await self.app(scope, receive, send)


def create_app(
    data_dir: Path,
    *,
    port: int = 8000,
    allowed_origins: tuple[str, ...] = (),
    render: Callable[[str, Path], bytes] | None = None,
    capacity: int = 4,
) -> Starlette:
    reference = ReferenceStore(data_dir)
    worker = SynthesisWorker(reference, render or ChatterboxSynthesizer("nano", "cpu"), capacity)
    hosts = [f"{host}:{port}" for host in ("127.0.0.1", "localhost", "[::1]")]
    if port == 80:
        hosts = ["127.0.0.1", "localhost", "[::1]"] + hosts
    security = TransportSecuritySettings(
        allowed_hosts=hosts + [urlsplit(origin).netloc for origin in allowed_origins],
        allowed_origins=[f"http://{host}" for host in hosts] + list(allowed_origins),
    )
    mcp = FastMCP(
        "Chatterbox",
        instructions="Upload a reference WAV at /, then call synthesize_speech with your transcript.",
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        transport_security=security,
        max_request_body_size=32 * 1024,
    )

    @mcp.tool(structured_output=False)
    async def synthesize_speech(text: str) -> AudioContent:
        """Speak an English transcript of 1–300 characters using the active reference recording."""
        try:
            wav = await worker.synthesize(normalize_transcript(text))
        except (ValueError, SynthesisError) as exc:
            raise ToolError(str(exc)) from exc
        return AudioContent(type="audio", mimeType="audio/wav", data=base64.b64encode(wav).decode("ascii"))

    async def generate_speech(request: Request) -> Response:
        media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if media_type != "text/plain":
            return audio_error("Send the transcript as UTF-8 plain text.", 415)

        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_TRANSCRIPT_BYTES:
                return audio_error("The transcript request is too large.", 413)
            body.extend(chunk)
        try:
            text = normalize_transcript(body.decode("utf-8"))
        except UnicodeDecodeError:
            return audio_error("Send the transcript as UTF-8 plain text.", 422)
        except ValueError as exc:
            return audio_error(str(exc), 422)
        try:
            wav = await worker.synthesize(text)
        except SynthesisError as exc:
            return audio_error(str(exc), 503)
        return Response(wav, media_type="audio/wav", headers=AUDIO_HEADERS)

    async def landing_page(request: Request) -> Response:
        return FileResponse(
            WEB_ROOT / "index.html",
            headers={
                "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
                "connect-src 'self'; media-src blob:; base-uri 'none'; form-action 'none'",
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-cache",
            },
        )

    async def manage_reference(request: Request) -> Response:
        try:
            if request.method in ("GET", "HEAD"):
                wav = await to_thread.run_sync(reference.read)
                return Response(wav, media_type="audio/wav", headers=AUDIO_HEADERS)

            if request.method == "DELETE":
                await to_thread.run_sync(reference.remove)
                return Response(status_code=204, headers=AUDIO_HEADERS)

            if request.headers.get("content-type", "").lower() != "audio/wav":
                return audio_error("Send the WAV file with Content-Type audio/wav.", 415)

            body = bytearray()
            async for chunk in request.stream():
                if len(body) + len(chunk) > MAX_REFERENCE_BYTES:
                    raise ReferenceTooLarge()
                body.extend(chunk)
            await to_thread.run_sync(reference.replace, body)
            return Response(status_code=204, headers=AUDIO_HEADERS)
        except FileNotFoundError:
            if request.method in ("GET", "HEAD"):
                return audio_error("No reference recording is active.", 404)
            return audio_error("Reference storage is unavailable. Check the service data directory.", 500)
        except ReferenceTooLarge as exc:
            return audio_error(str(exc), 413)
        except InvalidReference as exc:
            return audio_error(str(exc), 422)
        except OSError as exc:
            logger.error("Reference storage failed (%s)", type(exc).__name__)
            return audio_error("Reference storage is unavailable. Check the service data directory.", 500)

    mcp_app = mcp.streamable_http_app()

    @asynccontextmanager
    async def lifespan(app: Starlette):
        try:
            async with mcp.session_manager.run():
                yield
        finally:
            await to_thread.run_sync(worker.close)

    app = Starlette(
        routes=[
            Route("/", landing_page),
            Route("/reference", manage_reference, methods=["GET", "PUT", "DELETE"]),
            Route("/speech", generate_speech, methods=["POST"]),
            Mount("/static", app=StaticFiles(directory=WEB_ROOT)),
            Mount("/", app=mcp_app),
        ],
        lifespan=lifespan,
    )
    app.add_middleware(CheckRequestOrigin, settings=security)
    return app


def audio_error(message: str, status: int) -> Response:
    return PlainTextResponse(message, status_code=status, headers=AUDIO_HEADERS)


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
    parser.add_argument("--initial-reference", type=Path, help="Load this WAV if no recording is saved")
    parser.add_argument("--model", choices=["nano", "turbo"], default="nano")
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    parser.add_argument("--origin", type=http_origin, action="append", default=[], help="Allow this reverse proxy origin")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")

    try:
        reference = ReferenceStore(args.data_dir)
        if args.initial_reference and not reference.active.exists():
            with args.initial_reference.open("rb") as audio:
                reference.replace(audio.read(MAX_REFERENCE_BYTES + 1))
    except (OSError, InvalidReference) as exc:
        parser.error(str(exc))

    app = create_app(
        args.data_dir,
        port=args.port,
        allowed_origins=tuple(args.origin),
        render=ChatterboxSynthesizer(args.model, args.device),
    )
    uvicorn.run(app, host=args.host, port=args.port, workers=1, access_log=False)


if __name__ == "__main__":
    main()
