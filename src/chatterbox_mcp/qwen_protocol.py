from struct import Struct

from .reference import MAX_REFERENCE_BYTES

WORKER_PATH = "/internal/qwen-worker"
MAX_PLAYGROUND_CHARACTERS = 5_000
MAX_TRANSCRIPT_BYTES = 4 * MAX_PLAYGROUND_CHARACTERS
MAX_AUDIO_BYTES = 64 * 1024 * 1024
TRANSCRIPT_SIZE = Struct("!I")
MAX_REQUEST_BYTES = TRANSCRIPT_SIZE.size + MAX_TRANSCRIPT_BYTES + MAX_REFERENCE_BYTES
RENDER_ERROR = "synthesis failed"


def pack_request(text: str, reference: bytes) -> bytes:
    transcript = text.encode("utf-8")
    return TRANSCRIPT_SIZE.pack(len(transcript)) + transcript + reference


def unpack_request(message: bytes) -> tuple[str, bytes]:
    if not isinstance(message, bytes) or not TRANSCRIPT_SIZE.size <= len(message) <= MAX_REQUEST_BYTES:
        raise ValueError("Invalid synthesis request.")
    size, = TRANSCRIPT_SIZE.unpack_from(message)
    offset = TRANSCRIPT_SIZE.size
    if not 1 <= size <= MAX_TRANSCRIPT_BYTES:
        raise ValueError("Invalid transcript length.")
    text = message[offset:offset + size].decode("utf-8").strip()
    reference = message[offset + size:]
    if not 1 <= len(text) <= MAX_PLAYGROUND_CHARACTERS or not 1 <= len(reference) <= MAX_REFERENCE_BYTES:
        raise ValueError("Invalid transcript or reference recording.")
    return text, reference
