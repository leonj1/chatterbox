import asyncio
import base64
import struct
import subprocess
import wave
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
from time import monotonic, sleep

from behave import given, then, when
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import AudioContent, TextContent
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect

from chatterbox_mcp.qwen_protocol import (
    REFERENCE_CACHE_PROTOCOL,
    REFERENCE_MISS,
    RENDER_ERROR,
    SIMILARITY_UNAVAILABLE,
    VOICE_SIMILARITY_PROTOCOL,
    WORKER_PATH,
    unpack_request,
)


async def call_tool(url, text):
    async with streamable_http_client(f"{url}/mcp") as (read, write, _):
        async with ClientSession(read, write) as client:
            await client.initialize()
            return await client.call_tool("synthesize_speech", {"text": text})


async def list_tools(url):
    async with streamable_http_client(f"{url}/mcp") as (read, write, _):
        async with ClientSession(read, write) as client:
            await client.initialize()
            return (await client.list_tools()).tools


@given('the operator uploaded the {name} reference recording')
@when('the operator uploads the {name} reference recording')
def upload_reference(context, name):
    response = context.service.http.post(
        "/voices", params={"name": f"{name}.wav"}, content=context.recordings[name],
        headers={"Content-Type": "audio/wav", "Origin": context.service.url},
    )
    assert response.status_code == 201, response.text
    voice = response.json()
    assert voice["name"] == name
    context.voice_ids[name] = voice["id"]


@given('the service data directory contains a recording from the previous version')
def save_legacy_reference(context):
    (context.service.directory / "reference.wav").write_bytes(context.recordings["first"])
    context.voice_ids["first"] = "00000000-0000-0000-0000-000000000000"


@when('an MCP client connects to /mcp and lists tools')
def discover(context):
    context.tools = asyncio.run(list_tools(context.service.url))


@then('it discovers synthesize_speech with a required text argument')
def check_discovery(context):
    tool = next(tool for tool in context.tools if tool.name == "synthesize_speech")
    assert tool.inputSchema["required"] == ["text"]
    assert tool.inputSchema["properties"]["text"]["type"] == "string"


@when('the client calls synthesize_speech with the transcript "{text}"')
def submit_text(context, text):
    context.result = asyncio.run(call_tool(context.service.url, text))


@when('the client calls synthesize_speech with a {kind} transcript')
def submit_invalid(context, kind):
    submit_text(context, {"whitespace-only": " \t  ", "301-character": "x" * 301}[kind])


@then('the call returns one playable PCM WAV audio block with MIME type audio/wav')
def check_audio(context):
    result = context.result
    assert not result.isError, result.content
    assert result.structuredContent is None
    assert len(result.content) == 1
    audio = result.content[0]
    assert isinstance(audio, AudioContent) and audio.mimeType == "audio/wav", audio
    check_pcm_wav(base64.b64decode(audio.data, validate=True))


def check_pcm_wav(data):
    with wave.open(BytesIO(data), "rb") as wav:
        assert wav.getframerate() == 24_000
        assert wav.getnchannels() == 1 and wav.getsampwidth() == 2
        assert wav.getnframes() > 0
        assert any(wav.readframes(wav.getnframes()))


@then('the renderer received the transcript "{text}" and the {name} recording')
def check_model_inputs(context, text, name):
    assert context.renderer.calls[-1][:2] == (text, context.recordings[name])


@then('the renderer used the first recording throughout that call')
def check_snapshot(context):
    _, start, end = context.renderer.calls[0]
    assert start == end == context.recordings["first"]


@then('the MCP tool returns an error mentioning "{message}"')
def check_error(context, message):
    assert context.result.isError, context.result.content
    assert any(isinstance(block, TextContent) and message in block.text for block in context.result.content), context.result.content


@then('the renderer was never called')
def check_no_calls(context):
    assert not context.renderer.started.is_set()


@then('the renderer has been called {count:d} times')
def check_call_count(context, count):
    assert len(context.renderer.calls) == count


@given('the renderer is unavailable')
def fail_renderer(context):
    context.renderer.fail = True


@given('the renderer is still processing an MCP call')
def start_render(context):
    context.renderer.block = True
    pool = ThreadPoolExecutor(max_workers=1)
    context.add_cleanup(pool.shutdown)
    context.add_cleanup(context.renderer.release.set)
    context.running_call = pool.submit(asyncio.run, call_tool(context.service.url, "I started first."))
    assert context.renderer.started.wait(5), "The first synthesis never started"


@when('the renderer finishes its first call')
def finish_render(context):
    context.renderer.release.set()
    context.result = context.running_call.result(timeout=10)


@then('there is no private synthesis snapshot left on disk')
def check_no_snapshot(context):
    assert not list(context.service.directory.glob("synthesis-*"))


@when('the operator opens the landing page')
def open_page(context):
    context.response = context.service.http.get("/")


@then('the page shows a WAV and M4A file picker and an audio preview')
def check_page(context):
    assert context.response.status_code == 200
    assert 'type="file"' in context.response.text
    assert 'accept=".wav,.m4a,audio/wav,audio/mp4,audio/m4a,audio/x-m4a"' in context.response.text
    assert 'id="save"' not in context.response.text
    assert '<audio id="preview"' in context.response.text


@then('the Playground shows a text box, a Generate audio button, and an audio player')
def check_playground(context):
    assert context.response.status_code == 200
    assert context.response.headers["cache-control"] == "no-store"
    assert '<textarea id="transcript"' in context.response.text
    assert context.response.text.index('<select id="voice"') < context.response.text.index('<textarea id="transcript"')
    assert 'Enter up to 5,000 characters' in context.response.text
    assert 'id="generate" type="button"' in context.response.text
    assert '>Generate audio</button>' in context.response.text
    assert '<audio id="playground-audio" aria-label="Generated speech" controls' in context.response.text


@when('the Playground submits the transcript "{text}"')
def submit_playground(context, text, path="/speech"):
    context.response = context.service.http.post(
        path, content=text.encode("utf-8"),
        params=playground_voice_params(context),
        headers={"Content-Type": "text/plain; charset=UTF-8", "Origin": context.service.url},
    )


@when('the Playground selects the {name} recording')
def select_playground_voice(context, name):
    voices = context.service.http.get("/voices").json()
    voice_id = context.voice_ids[name]
    assert any(voice["id"] == voice_id for voice in voices)
    context.playground_voice = voice_id


def playground_voice_params(context):
    return {"voice": context.playground_voice} if context.playground_voice is not None else {}


@when('the Playground submits a {length:d}-character transcript to {path}')
def submit_long_playground_transcript(context, length, path):
    submit_playground(context, "x" * length, path)


@given('the Playground renderer is paused')
def pause_playground_renderer(context):
    context.renderer.block = True


@given('the synthesis queue accepts two requests')
def expand_queue(context):
    context.service.capacity = 2
    restart_service(context)


@when('the browser starts a speech job with a {length:d}-character transcript')
def start_long_speech_job(context, length):
    start_speech_job(context, "𝄞" * length)  # Four UTF-8 bytes per character.


@when('the browser starts a speech job with the transcript "{text}"')
def start_speech_job(context, text):
    context.transcript = text
    response = context.service.http.post(
        "/speech/jobs", content=context.transcript.encode("utf-8"),
        params=playground_voice_params(context),
        headers={"Content-Type": "text/plain; charset=UTF-8", "Origin": context.service.url},
    )
    assert response.status_code == 202, response.text
    assert response.headers.get("x-speech-engine") == (
        "qwen3-tts-gpu" if context.service.qwen_worker_token else None
    )
    context.result_path = response.headers["location"]


@then('the speech job is pending')
def check_pending_speech_job(context):
    assert context.renderer.started.wait(5)
    assert context.service.http.get(context.result_path).status_code == 202


@when('the Playground renderer resumes')
def resume_playground_renderer(context):
    context.renderer.release.set()


@then('the speech job ends with HTTP {status:d}')
def check_speech_job_result(context, status):
    wait_for_speech_job(context, status, "GET")


@then('a HEAD request can check that the speech job is ready')
def check_speech_job_head(context):
    wait_for_speech_job(context, 200, "HEAD")
    assert not context.response.content


def wait_for_speech_job(context, status, method):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        context.response = context.service.http.request(method, context.result_path)
        if context.response.status_code != 202:
            check_status(context, status)
            return
        sleep(0.01)
    raise AssertionError("The speech job did not finish")


def connect_qwen_worker(context, token, *, subprotocols=None):
    url = context.service.url.replace("http://", "ws://", 1)
    headers = {"Authorization": f"Bearer {token}"} if token else None
    return connect(
        f"{url}{WORKER_PATH}", additional_headers=headers, subprotocols=subprotocols, open_timeout=5, close_timeout=1,
    )


@when('a worker tries to connect with {credentials}')
def reject_qwen_worker(context, credentials):
    token = {
        "the wrong token": "wrong-token",
        "no token": None,
        "the right token while a worker is connected": context.service.qwen_worker_token,
    }[credentials]
    try:
        with connect_qwen_worker(context, token):
            raise AssertionError("Unexpected worker connection accepted")
    except InvalidStatus as exc:
        assert exc.response.status_code == 403


@given('the Qwen worker connects')
@when('the Qwen worker reconnects')
def attach_qwen_worker(context):
    context.qwen_worker = connect_qwen_worker(context, context.service.qwen_worker_token)
    context.add_cleanup(context.qwen_worker.close)


@given('a Qwen worker with an empty reference cache connects')
@when('a Qwen worker with an empty reference cache reconnects')
def attach_caching_qwen_worker(context):
    context.qwen_worker = connect_qwen_worker(
        context, context.service.qwen_worker_token, subprotocols=[REFERENCE_CACHE_PROTOCOL],
    )
    assert context.qwen_worker.subprotocol == REFERENCE_CACHE_PROTOCOL
    context.add_cleanup(context.qwen_worker.close)


@given('a Qwen worker that supports voice similarity connects')
def attach_scoring_qwen_worker(context):
    context.qwen_worker = connect_qwen_worker(
        context, context.service.qwen_worker_token,
        subprotocols=[VOICE_SIMILARITY_PROTOCOL, REFERENCE_CACHE_PROTOCOL],
    )
    assert context.qwen_worker.subprotocol == VOICE_SIMILARITY_PROTOCOL
    context.add_cleanup(context.qwen_worker.close)


@when('the Qwen worker disconnects')
def close_qwen_worker(context):
    context.qwen_worker.close()


@when('the Qwen worker disconnects during synthesis')
def disconnect_qwen_worker(context):
    unpack_request(context.qwen_worker.recv(timeout=5))
    context.qwen_worker.close()


@when('the Qwen worker reports a synthesis failure')
def fail_qwen_worker(context):
    unpack_request(context.qwen_worker.recv(timeout=5))
    context.qwen_worker.send(RENDER_ERROR)


@when('the Qwen worker receives the {name} recording and returns audio')
def reply_from_qwen_worker(context, name):
    assert unpack_request(context.qwen_worker.recv(timeout=5)) == (context.transcript, context.recordings[name])
    context.qwen_worker.send(context.generated_wav)


@when('the Qwen worker handles a cache {status} for the {name} recording and returns audio')
def reply_from_caching_qwen_worker(context, status, name):
    worker = context.qwen_worker
    recording = context.recordings[name]
    message = worker.recv(timeout=5)
    assert unpack_request(message, cache_enabled=True) == (context.transcript, sha256(recording).digest())
    if status == "miss":
        worker.send(REFERENCE_MISS)
        assert worker.recv(timeout=5) == recording
    worker.send(context.generated_wav)


@when('the scoring worker receives the {name} recording and returns audio with a score of {score:d}')
def return_voice_similarity(context, name, score):
    reply_from_scoring_qwen_worker(context, name, cache_miss=True, score=score)


@when('the scoring worker receives the {name} recording and returns audio without scoring')
def skip_voice_similarity(context, name):
    reply_from_scoring_qwen_worker(context, name, cache_miss=True, score=None)


@when('the scoring worker reuses the {name} recording and returns audio without a score')
def return_voice_similarity_unavailable(context, name):
    reply_from_scoring_qwen_worker(context, name, cache_miss=False, score=SIMILARITY_UNAVAILABLE)


def reply_from_scoring_qwen_worker(context, name, *, cache_miss, score):
    worker = context.qwen_worker
    recording = context.recordings[name]
    message = worker.recv(timeout=5)
    assert message[0] == (score is not None)
    assert unpack_request(message[1:], cache_enabled=True) == (context.transcript, sha256(recording).digest())
    if cache_miss:
        worker.send(REFERENCE_MISS)
        assert worker.recv(timeout=5) == recording
    prefix = bytes([score]) if score is not None else b''
    worker.send(prefix + context.generated_wav)


@when('an MCP client starts a call with the transcript "{text}"')
def start_qwen_tool_call(context, text):
    context.transcript = text
    pool = ThreadPoolExecutor(max_workers=1)
    context.add_cleanup(pool.shutdown, wait=False)
    context.running_call = pool.submit(asyncio.run, call_tool(context.service.url, text))


@then('the MCP call finishes')
def finish_qwen_tool_call(context):
    context.result = context.running_call.result(timeout=5)


@then('the speech job returns playable PCM WAV audio')
def check_speech_job_audio(context):
    check_speech_job_result(context, 200)
    assert context.response.headers.get("x-speech-engine") == (
        "qwen3-tts-gpu" if context.service.qwen_worker_token else None
    )
    check_playground_audio(context)


@then('the audio response includes a voice similarity score of {score:d}')
def check_voice_similarity(context, score):
    assert context.response.headers['x-voice-similarity'] == str(score)


@then('the audio response omits the voice similarity score')
def check_voice_similarity_unavailable(context):
    assert 'x-voice-similarity' not in context.response.headers


@then('the speech job result cannot be fetched again')
def check_delivered_result(context):
    response = context.service.http.get(context.result_path)
    assert response.status_code == 404
    assert response.headers["cache-control"] == "no-store"


@then('the renderer received the full transcript and the {name} recording')
def check_full_transcript(context, name):
    check_model_inputs(context, context.transcript, name)


@then('the Playground receives playable PCM WAV audio')
def check_playground_audio(context):
    assert context.response.status_code == 200, context.response.text
    assert context.response.headers["content-type"] == "audio/wav"
    assert context.response.headers["cache-control"] == "no-store"
    check_pcm_wav(context.response.content)


@then('the Playground error mentions "{message}"')
def check_playground_error(context, message):
    assert message in context.response.text


@then('the browser can retrieve the {name} recording for playback')
def check_preview(context, name):
    voice_id = context.voice_ids[name]
    voices = context.service.http.get("/voices")
    assert voices.status_code == 200
    assert voices.headers["cache-control"] == "no-store"
    assert any(voice["id"] == voice_id for voice in voices.json())
    response = context.service.http.get(f"/voices/{voice_id}")
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"
    assert response.headers["cache-control"] == "no-store"
    assert response.content == context.recordings[name]


def m4a_recording(context, seconds):
    path = context.service.directory / "fixture.m4a"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=sample_rate=44100:duration={seconds}",
         "-c:a", "aac", str(path)],
        check=True, timeout=10,
    )
    return path.read_bytes()


@when('the operator uploads an M4A recording of {seconds:d} seconds as {media_type}')
def upload_m4a(context, seconds, media_type):
    context.response = context.service.http.post(
        "/voices", params={"name": "fixture.m4a"}, content=m4a_recording(context, seconds),
        headers={"Content-Type": media_type, "Origin": context.service.url},
    )
    check_status(context, 201)
    context.voice_ids["converted"] = context.response.json()["id"]


@then('the saved recording plays as {seconds:d} seconds of PCM WAV')
def check_converted_preview(context, seconds, tolerance=0):
    voice_id = context.voice_ids.get("converted")
    response = context.service.http.get(f"/voices/{voice_id}" if voice_id else "/reference")
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"
    check_pcm_wav(response.content)
    with wave.open(BytesIO(response.content), "rb") as wav:
        actual = wav.getnframes() / wav.getframerate()
        assert seconds <= actual <= seconds + tolerance, actual
    context.recordings["converted"] = response.content


@then('the saved recording contains approximately {seconds:d} seconds of playable PCM WAV')
def check_recovered_preview(context, seconds):
    check_converted_preview(context, seconds, tolerance=0.025)


@when('the operator uploads a {seconds:d}-second M4A whose header reports {reported:d} seconds')
def upload_m4a_with_stale_duration(context, seconds, reported):
    data = bytearray(m4a_recording(context, seconds))
    # Change the media header duration while leaving the AAC packets intact.
    media_header = data.index(b"mdhd")
    assert data[media_header + 4] == 0, "The MP4 media header must use 32-bit fields"
    time_scale = struct.unpack_from(">I", data, media_header + 16)[0]
    struct.pack_into(">I", data, media_header + 20, time_scale * reported)
    context.response = context.service.http.put(
        "/reference", content=bytes(data), headers={"Content-Type": "audio/mp4"},
    )


@when('the operator uploads malformed M4A audio')
def upload_invalid_m4a(context):
    context.response = context.service.http.post(
        "/voices", content=b"Invalid M4A", headers={"Content-Type": "audio/mp4"},
    )


@when('the service restarts')
def restart_service(context):
    context.service.stop()
    context.service.start()


@when('the operator removes the default reference recording')
def remove_reference(context):
    response = context.service.http.delete("/reference", headers={"Origin": context.service.url})
    assert response.status_code == 204


@when('the operator removes the {name} recording')
def remove_saved_voice(context, name):
    response = context.service.http.delete(f"/voices/{context.voice_ids[name]}")
    assert response.status_code == 204


@then('no reference is available for playback')
def check_missing(context):
    assert context.service.http.get("/reference").status_code == 404
    assert context.service.http.get("/voices").json() == []


@when('the operator uploads a {kind} WAV file')
def upload_invalid(context, kind):
    context.response = context.service.http.post(
        "/voices", content=context.invalid_recordings[kind], headers={"Content-Type": "audio/wav"},
    )


@then('the upload is rejected with HTTP {status:d}')
@then('the HTTP response status is {status:d}')
def check_status(context, status):
    assert context.response.status_code == status, context.response.text


@when('a request to the MCP endpoint uses an untrusted Host header')
def wrong_host(context):
    context.response = context.service.http.post("/mcp", headers={"Host": "untrusted.example"})


@when('a request tries to delete the recording from an untrusted Origin')
def wrong_origin(context):
    context.response = context.service.http.delete("/reference", headers={"Origin": "https://untrusted.example"})
