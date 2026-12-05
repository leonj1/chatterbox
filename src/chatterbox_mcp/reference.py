import os
import subprocess
import wave
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

MAX_REFERENCE_BYTES = 10 * 1024 * 1024
MIN_REFERENCE_SECONDS = 6
MAX_REFERENCE_SECONDS = 30
WAV_MEDIA_TYPE = "audio/wav"
M4A_MEDIA_TYPES = frozenset({"audio/mp4", "audio/m4a", "audio/x-m4a"})
REFERENCE_MEDIA_TYPES = M4A_MEDIA_TYPES | {WAV_MEDIA_TYPE}


class InvalidReference(ValueError):
    pass


class ReferenceTooLarge(InvalidReference):
    def __init__(self):
        super().__init__("Choose a WAV or M4A file of 10 MiB or less.")


class ReferenceDecoderUnavailable(InvalidReference):
    pass


def check_duration(seconds: float) -> None:
    if not MIN_REFERENCE_SECONDS <= seconds <= MAX_REFERENCE_SECONDS:
        raise InvalidReference("Choose a recording between 6 and 30 seconds long.")


def validate_reference(data: bytes | bytearray) -> None:
    try:
        with wave.open(BytesIO(data), "rb") as audio:
            rate = audio.getframerate()
            channels = audio.getnchannels()
            frames = audio.getnframes()
            width = audio.getsampwidth()
            if channels not in (1, 2) or width not in (1, 2, 3, 4) or not 8_000 <= rate <= 96_000:
                raise InvalidReference("Use mono or stereo PCM WAV at 8–96 kHz and 8, 16, 24, or 32 bits per sample.")
            check_duration(frames / rate)
            if len(audio.readframes(frames)) != frames * channels * width:
                raise InvalidReference("The WAV file is incomplete. Export it again and retry.")
    except (wave.Error, EOFError) as exc:
        raise InvalidReference("Choose a valid, uncompressed PCM WAV file.") from exc


def convert_m4a(data: bytes | bytearray, directory: Path) -> bytes:
    with TemporaryDirectory(dir=directory.resolve(), prefix="upload-") as temp:
        source = Path(temp) / "reference.m4a"
        target = Path(temp) / "reference.wav"
        source.write_bytes(data)
        input_options = ["-protocol_whitelist", "file", "-f", "mov", "-enable_drefs", "0"]
        try:
            probe = subprocess.run(
                ["ffprobe", "-v", "error", *input_options, "-select_streams", "a:0",
                 "-show_entries", "stream=duration", "-of", "csv=p=0", str(source)],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, timeout=10,
            )
            try:
                duration = float(probe.stdout)
            except ValueError as exc:
                raise InvalidReference("Choose an M4A file with a readable audio track.") from exc
            check_duration(duration)
            # AAC can decode extra samples at the end. Trim to the audio track's duration.
            subprocess.run(
                ["ffmpeg", "-v", "error", "-nostdin", "-xerror", *input_options,
                 "-threads", "1", "-i", str(source), "-map", "0:a:0", "-t", str(duration),
                 "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le",
                 "-fs", str(MAX_REFERENCE_BYTES), str(target)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=10,
            )
        except FileNotFoundError as exc:
            raise ReferenceDecoderUnavailable("Install FFmpeg and ffprobe on the server to upload M4A files.") from exc
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            raise InvalidReference("Could not read the M4A audio. Export it again and retry.") from exc
        return target.read_bytes()


class ReferenceStore:
    def __init__(self, directory: Path):
        self.directory = directory
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.active = directory / "reference.wav"

    def replace(self, data: bytes | bytearray, media_type: str = WAV_MEDIA_TYPE) -> None:
        if len(data) > MAX_REFERENCE_BYTES:
            raise ReferenceTooLarge()
        if media_type in M4A_MEDIA_TYPES:
            data = convert_m4a(data, self.directory)
        validate_reference(data)
        with NamedTemporaryFile(dir=self.directory, delete=False) as upload:
            staged = Path(upload.name)
            try:
                upload.write(data)
                upload.close()
                os.replace(staged, self.active)
            finally:
                staged.unlink(missing_ok=True)

    def read(self) -> bytes:
        return self.active.read_bytes()

    def remove(self) -> None:
        self.active.unlink(missing_ok=True)

    @contextmanager
    def snapshot(self):
        data = self.read()
        with TemporaryDirectory(dir=self.directory, prefix="synthesis-") as directory:
            path = Path(directory) / "reference.wav"
            path.write_bytes(data)
            yield path
