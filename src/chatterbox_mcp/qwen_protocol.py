from hashlib import sha256
from struct import Struct

from .reference import MAX_REFERENCE_BYTES

WORKER_PATH = "/internal/qwen-worker"
MAX_PLAYGROUND_CHARACTERS = 5_000
MAX_TRANSCRIPT_BYTES = 4 * MAX_PLAYGROUND_CHARACTERS
MAX_AUDIO_BYTES = 64 * 1024 * 1024
MAX_VOICE_EXCERPT_SECONDS = 30
TRANSCRIPT_SIZE = Struct("!I")
MAX_REQUEST_BYTES = TRANSCRIPT_SIZE.size + MAX_TRANSCRIPT_BYTES + MAX_REFERENCE_BYTES
RENDER_ERROR = "synthesis failed"
# With this subprotocol the request ends with a digest. On a miss, the next
# server message contains only the reference WAV for that request.
REFERENCE_CACHE_PROTOCOL = "qwen-reference-cache-v1"
REFERENCE_MISS = "reference missing"
REFERENCE_DIGEST_BYTES = sha256().digest_size
# v2 keeps the reference cache and prefixes each request with a scoring flag.
# If requested, the response starts with a score byte before the WAV.
VOICE_SIMILARITY_PROTOCOL = "qwen-voice-similarity-v2"
SIMILARITY_UNAVAILABLE = 255


def pack_request(text: str, reference: bytes) -> bytes:
    transcript = text.encode("utf-8")
    return TRANSCRIPT_SIZE.pack(len(transcript)) + transcript + reference


def unpack_request(message: bytes, *, cache_enabled: bool = False) -> tuple[str, bytes]:
    if not isinstance(message, bytes) or not TRANSCRIPT_SIZE.size <= len(message) <= MAX_REQUEST_BYTES:
        raise ValueError("Invalid synthesis request.")
    size, = TRANSCRIPT_SIZE.unpack_from(message)
    offset = TRANSCRIPT_SIZE.size
    if not 1 <= size <= MAX_TRANSCRIPT_BYTES:
        raise ValueError("Invalid transcript length.")
    text = message[offset:offset + size].decode("utf-8").strip()
    reference = message[offset + size:]
    if not 1 <= len(text) <= MAX_PLAYGROUND_CHARACTERS:
        raise ValueError("Invalid transcript.")
    if cache_enabled:
        if len(reference) != REFERENCE_DIGEST_BYTES:
            raise ValueError("Invalid reference digest.")
    elif not 1 <= len(reference) <= MAX_REFERENCE_BYTES:
        raise ValueError("Invalid reference recording.")
    return text, reference
