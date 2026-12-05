import os
import wave
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

MAX_REFERENCE_BYTES = 10 * 1024 * 1024


class InvalidReference(ValueError):
    pass


class ReferenceTooLarge(InvalidReference):
    def __init__(self):
        super().__init__("Choose a WAV file of 10 MiB or less.")


def validate_reference(data: bytes | bytearray) -> None:
    if len(data) > MAX_REFERENCE_BYTES:
        raise ReferenceTooLarge()

    try:
        with wave.open(BytesIO(data), "rb") as audio:
            rate = audio.getframerate()
            channels = audio.getnchannels()
            frames = audio.getnframes()
            width = audio.getsampwidth()
            if channels not in (1, 2) or width not in (1, 2, 3, 4) or not 8_000 <= rate <= 96_000:
                raise InvalidReference("Use mono or stereo PCM WAV at 8–96 kHz and 8, 16, 24, or 32 bits per sample.")
            if not 6 * rate <= frames <= 30 * rate:
                raise InvalidReference("Choose a recording between 6 and 30 seconds long.")
            if len(audio.readframes(frames)) != frames * channels * width:
                raise InvalidReference("The WAV file is incomplete. Export it again and retry.")
    except (wave.Error, EOFError) as exc:
        raise InvalidReference("Choose a valid, uncompressed PCM WAV file.") from exc


class ReferenceStore:
    def __init__(self, directory: Path):
        self.directory = directory
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.active = directory / "reference.wav"

    def replace(self, data: bytes | bytearray) -> None:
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
