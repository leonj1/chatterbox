import json
import os
import subprocess
import wave
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

MAX_REFERENCE_BYTES = 10 * 1024 * 1024
MIN_REFERENCE_SECONDS = 6
MAX_REFERENCE_SECONDS = 60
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
        raise InvalidReference(
            f"Choose a recording between {MIN_REFERENCE_SECONDS} and {MAX_REFERENCE_SECONDS} seconds long. "
            f"Found {seconds:.3f} seconds of audio."
        )


def validate_reference(data: bytes | bytearray) -> None:
    try:
        with wave.open(BytesIO(data), "rb") as audio:
            rate = audio.getframerate()
            channels = audio.getnchannels()
            frames = audio.getnframes()
            width = audio.getsampwidth()
            if channels not in (1, 2) or width not in (1, 2, 3, 4) or not 8_000 <= rate <= 96_000:
                raise InvalidReference("Use mono or stereo PCM WAV at 8–96 kHz and 8, 16, 24, or 32 bits per sample.")
            if len(audio.readframes(frames)) != frames * channels * width:
                raise InvalidReference("The WAV file is incomplete. Export it again and retry.")
            check_duration(frames / rate)
    except (wave.Error, EOFError) as exc:
        raise InvalidReference("Choose a valid, uncompressed PCM WAV file.") from exc


def trim_aac_padding(data: bytes, track: dict) -> bytes:
    if track.get("codec_name") != "aac":
        return data
    try:
        duration = float(track["duration"])
        sample_rate = int(track["sample_rate"])
    except (KeyError, ValueError):
        return data
    if duration <= 0 or sample_rate <= 0:
        return data

    with wave.open(BytesIO(data), "rb") as audio:
        rate = audio.getframerate()
        # Use the reported duration only when it differs by at most one AAC frame.
        extra_seconds = audio.getnframes() / rate - duration
        if not 0 < extra_seconds <= 1024 / sample_rate:
            return data
        frames = audio.readframes(round(duration * rate))
        output = BytesIO()
        with wave.open(output, "wb") as trimmed:
            trimmed.setparams(audio.getparams())
            trimmed.writeframes(frames)
        return output.getvalue()


def convert_m4a(data: bytes | bytearray, directory: Path) -> bytes:
    with TemporaryDirectory(dir=directory.resolve(), prefix="upload-") as temp:
        source = Path(temp) / "reference.m4a"
        target = Path(temp) / "reference.wav"
        source.write_bytes(data)
        input_options = ["-protocol_whitelist", "file", "-f", "mov", "-enable_drefs", "0"]
        try:
            probe = subprocess.run(
                ["ffprobe", "-v", "error", *input_options, "-select_streams", "a:0",
                 "-show_entries", "stream=codec_name,sample_rate,duration", "-of", "json", str(source)],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, timeout=10,
            )
            tracks = json.loads(probe.stdout)["streams"]
            if not tracks:
                raise InvalidReference("Choose an M4A file with a readable audio track.")
            # Measure decoded samples and stop once there is enough audio to reject a long file.
            subprocess.run(
                ["ffmpeg", "-v", "error", "-nostdin", "-xerror", *input_options,
                 "-threads", "1", "-i", str(source), "-map", "0:a:0", "-af", "asetpts=N/SR/TB",
                 "-t", str(MAX_REFERENCE_SECONDS + 1),
                 "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le",
                 "-fs", str(MAX_REFERENCE_BYTES), str(target)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=10,
            )
        except FileNotFoundError as exc:
            raise ReferenceDecoderUnavailable("Install FFmpeg and ffprobe on the server to upload M4A files.") from exc
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            raise InvalidReference("Could not read the M4A audio. Export it again and retry.") from exc
        return trim_aac_padding(target.read_bytes(), tracks[0])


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
    def snapshot(self, data: bytes):
        with TemporaryDirectory(dir=self.directory, prefix="synthesis-") as directory:
            path = Path(directory) / "reference.wav"
            path.write_bytes(data)
            yield path
