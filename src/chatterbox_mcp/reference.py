import json
import subprocess
import wave
from contextlib import contextmanager
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from uuid import UUID, uuid4

MAX_REFERENCE_BYTES = 10 * 1024 * 1024
WAV_MEDIA_TYPE = "audio/wav"
M4A_MEDIA_TYPES = frozenset({"audio/mp4", "audio/m4a", "audio/x-m4a"})
REFERENCE_MEDIA_TYPES = M4A_MEDIA_TYPES | {WAV_MEDIA_TYPE}
LEGACY_VOICE_ID = UUID(int=0)


@dataclass(frozen=True)
class Voice:
    id: UUID
    name: str


class InvalidReference(ValueError):
    pass


class ReferenceTooLarge(InvalidReference):
    def __init__(self):
        super().__init__("Choose a WAV or M4A file of 10 MiB or less.")


class ReferenceDecoderUnavailable(InvalidReference):
    pass


def validate_reference(data: bytes | bytearray) -> None:
    try:
        with wave.open(BytesIO(data), "rb") as audio:
            rate = audio.getframerate()
            channels = audio.getnchannels()
            frames = audio.getnframes()
            width = audio.getsampwidth()
            if channels not in (1, 2) or width not in (1, 2, 3, 4) or not 8_000 <= rate <= 96_000:
                raise InvalidReference("Use mono or stereo PCM WAV at 8–96 kHz and 8, 16, 24, or 32 bits per sample.")
            if not frames:
                raise InvalidReference("Choose a recording that contains audio.")
            if len(audio.readframes(frames)) != frames * channels * width:
                raise InvalidReference("The WAV file is incomplete. Export it again and retry.")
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
            subprocess.run(
                ["ffmpeg", "-v", "error", "-nostdin", "-xerror", *input_options,
                 "-threads", "1", "-i", str(source), "-map", "0:a:0", "-af", "asetpts=N/SR/TB",
                 "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(target)],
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
        self.legacy = directory / "reference.wav"
        self.voices = directory / "voices"
        self.voices.mkdir(mode=0o700, exist_ok=True)
        self.lock = Lock()

    def add(self, data: bytes | bytearray, media_type: str = WAV_MEDIA_TYPE, name: str = "") -> Voice:
        if len(data) > MAX_REFERENCE_BYTES:
            raise ReferenceTooLarge()
        if media_type in M4A_MEDIA_TYPES:
            data = convert_m4a(data, self.directory)
        validate_reference(data)
        voice_id = uuid4()
        base_name = " ".join(Path(name).stem.split())[:160] or "Recording"
        with TemporaryDirectory(dir=self.directory.resolve(), prefix="voice-") as temp:
            staged = Path(temp)
            (staged / "reference.wav").write_bytes(data)
            with self.lock:
                used_names = {voice.name.casefold() for voice in self._list()}
                label = base_name
                suffix = 2
                while label.casefold() in used_names:
                    label = f"{base_name} ({suffix})"
                    suffix += 1
                (staged / "name").write_text(label, encoding="utf-8")
                staged.rename(self.voices / str(voice_id))
        return Voice(voice_id, label)

    def _list(self) -> list[Voice]:
        folders = sorted(self.voices.iterdir(), key=lambda folder: folder.stat().st_mtime_ns, reverse=True)
        voices = [Voice(UUID(folder.name), (folder / "name").read_text(encoding="utf-8")) for folder in folders]
        if self.legacy.is_file():
            voices.append(Voice(LEGACY_VOICE_ID, "Saved recording"))
        return voices

    def list(self) -> list[Voice]:
        with self.lock:
            return self._list()

    def _resolve(self, voice_id: UUID | None) -> UUID:
        if voice_id is not None:
            return voice_id
        voices = self._list()
        if not voices:
            raise FileNotFoundError
        return voices[0].id

    def read(self, voice_id: UUID | None = None) -> bytes:
        with self.lock:
            voice_id = self._resolve(voice_id)
            if voice_id == LEGACY_VOICE_ID:
                return self.legacy.read_bytes()
            return (self.voices / str(voice_id) / "reference.wav").read_bytes()

    def remove(self, voice_id: UUID | None = None) -> None:
        with self.lock:
            voice_id = self._resolve(voice_id)
            if voice_id == LEGACY_VOICE_ID:
                self.legacy.unlink()
                return
            with TemporaryDirectory(dir=self.directory.resolve(), prefix="removed-") as temp:
                (self.voices / str(voice_id)).rename(Path(temp) / "voice")

    @contextmanager
    def snapshot(self, data: bytes):
        with TemporaryDirectory(dir=self.directory, prefix="synthesis-") as directory:
            path = Path(directory) / "reference.wav"
            path.write_bytes(data)
            yield path
