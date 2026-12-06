![Chatterbox Multilingual Image](./Chatterbox-Multilingual.png)


# Chatterbox TTS

> [!IMPORTANT]
> **As of August 2026, Chatterbox is retired research and is no longer maintained.**
>
> Resemble AI does not sell text-to-speech, voice cloning, or any other voice AI product, and this repository is not a Resemble AI product. The code stays public as an archive under the MIT license, with no support, updates, or paid tier.
>
> Resemble AI now builds AI detection models for deepfakes, synthetic media, and AI agents. [Read why we went all in on deepfake detection.](https://www.resemble.ai/resources/why-a-former-voice-ai-company-went-all-in-on-deepfake-detection)

[![Alt Text](https://img.shields.io/badge/listen-demo_samples-blue)](https://resemble-ai.github.io/chatterbox_demopage/)
[![Alt Text](https://huggingface.co/datasets/huggingface/badges/resolve/main/open-in-hf-spaces-sm.svg)](https://huggingface.co/spaces/ResembleAI/Chatterbox-Multilingual-TTS)
[![Alt Text](https://static-public.podonos.com/badges/insight-on-pdns-sm-dark.svg)](https://podonos.com/resembleai/chatterbox)
[![Discord](https://img.shields.io/discord/1377773249798344776?label=join%20discord&logo=discord&style=flat)](https://discord.gg/rJq9cRJBJ6)

*Made with ♥️ by* <a href="https://resemble.ai" target="_blank"><img width="100" alt="resemble-logo-horizontal" src="https://github.com/user-attachments/assets/35cf756b-3506-4943-9c72-c05ddfa4e525" /></a>

**Chatterbox** is a family of state-of-the-art, open-source text-to-speech models by Resemble AI.

## Latest Release: Chatterbox Multilingual V3

**Chatterbox Multilingual V3** is the latest general-purpose multilingual TTS model in the Chatterbox family. It keeps the same 0.5B model size while improving speaker similarity, reducing hallucinations, and producing more natural, conversational speech across languages.

V3 is designed for broad language coverage like V2, but with stronger stability and more expressive generation. It is the recommended multilingual model for users who want one voice cloning model that works across many languages.

Alongside V3, we are releasing the **Single Language Pack**: dedicated finetunes for priority languages where tighter quality control, stronger language-specific behavior, and more specialized speech generation are valuable.

- **Broad Multilingual Coverage:** Designed as the main general-purpose multilingual Chatterbox model, supporting wide language coverage similar to V2.
- **Single Language Pack:** Dedicated single-language models provide stronger specialization and quality control where language- and regional-dialect-specific performance matters most.
- **More Consistent Speaker Similarity:** Improves voice identity and accent preservation across languages, making cross-language voice cloning more stable and reliable.
- **Reduced Hallucination:** V3 is optimized to reduce unwanted continuation, repetition, and off-prompt speech, especially in cases where earlier multilingual models were less stable.

For low-latency English voice agents, **Chatterbox-Turbo** is our most efficient model. Built on a streamlined 350M parameter architecture, **Turbo** delivers high-quality speech with less compute and VRAM than our previous models. We have also distilled the speech-token-to-mel decoder, previously a bottleneck, reducing generation from 10 steps to just **one**, while retaining high-fidelity audio output.

**Paralinguistic tags** are now native to the Turbo model, allowing you to use `[cough]`, `[laugh]`, `[chuckle]`, and more to add distinct realism. While Turbo was built primarily for low-latency voice agents, it excels at narration and creative workflows.

For the most resource-constrained deployments, **Chatterbox-Nano** shares Turbo's architecture in an even smaller 110M parameter package. It targets on-device and CPU inference — running **3x faster than realtime on 8 CPU cores** — while keeping the same single-step decoder and native paralinguistic tag support. Nano is the recommended model when memory and latency budgets are tightest.

If you like the model but need to scale or tune it for higher accuracy, check out our competitively priced TTS service (<a href="https://resemble.ai">link</a>). It delivers reliable performance with ultra-low latency of sub 200ms—ideal for production use in agents, applications, or interactive media.

<img width="1200" height="600" alt="Podonos Turbo Eval" src="https://storage.googleapis.com/chatterbox-demo-samples/turbo/podonos_turbo.png" />

### ⚡ Model Zoo

Choose the right model for your application.

| Model                                                                                                           | Size | Languages | Key Features                                            | Best For                                     | 🤗                                                                  | Examples |
|:----------------------------------------------------------------------------------------------------------------| :--- | :--- |:--------------------------------------------------------|:---------------------------------------------|:--------------------------------------------------------------------------| :--- |
| **Chatterbox-Turbo**                                                                                            | **350M** | **English** | Paralinguistic Tags (`[laugh]`), Lower Compute and VRAM | Zero-shot voice agents,  Production          | [Demo](https://huggingface.co/spaces/ResembleAI/chatterbox-turbo-demo)        | [Listen](https://resemble-ai.github.io/chatterbox_turbo_demopage/) |
| **Chatterbox-Nano**                                                                                             | **110M** | **English** | Same architecture as Turbo, Paralinguistic Tags, Runs on CPU (3x realtime on 8 cores) | On-device / CPU inference, tight latency & memory budgets | [Model](https://huggingface.co/ResembleAI/chatterbox-nano)        | — |
| **Chatterbox-Multilingual V3** [(Language list)](#supported-languages)                                          | **500M** | **23+** | Improved speaker similarity, reduced hallucinations, more natural multilingual speech | Global applications, localization, cross-language voice cloning | [Demo](https://huggingface.co/spaces/ResembleAI/Chatterbox-Multilingual-TTS) | [Listen](https://resemble-ai.github.io/chatterbox_demopage/) |
| **Single Language Pack** [(Models)](#single-language-pack)                                                      | 500M each | 6 dedicated finetunes | Language- and region-specific quality control           | Priority languages and dialect-sensitive applications | [Models](#single-language-pack) | [Demos](#single-language-pack) |
| Chatterbox [(Tips and Tricks)](#original-chatterbox-tips)                                                       | 500M | English | CFG & Exaggeration tuning                               | General zero-shot TTS with creative controls | [Demo](https://huggingface.co/spaces/ResembleAI/Chatterbox)              | [Listen](https://resemble-ai.github.io/chatterbox_demopage/) |

## Installation
```shell
pip install chatterbox-tts
```

Alternatively, you can install from source:
```shell
# conda create -yn chatterbox python=3.11
# conda activate chatterbox

git clone https://github.com/resemble-ai/chatterbox.git
cd chatterbox
pip install -e .
```
We developed and tested Chatterbox on Python 3.11 on Debian 11 OS; the versions of the dependencies are pinned in `pyproject.toml` to ensure consistency. You can modify the code or dependencies in this installation mode.

## Chatterbox MCP

Install and launch the single-operator service from this checkout.

```sh
pip install -e '.[mcp]'
chatterbox-mcp
```

Open `http://127.0.0.1:8000/` and upload a WAV or M4A file up to 10 MiB. WAV uploads must be mono or stereo PCM at 8–96 kHz. For M4A uploads, install `ffmpeg` and `ffprobe` on the server's PATH. The service converts M4A to WAV for playback and synthesis. About 10 seconds of clear speech works well. Chatterbox Nano and Turbo require more than five seconds for synthesis. Use a voice you have permission to use.

Choosing a file uploads it immediately and adds it to the saved voices. The page lets you play or remove the selected recording. By default the service saves voices in `.chatterbox-mcp/`. Use `--data-dir` to change the location or `--initial-reference voice.wav` or `--initial-reference voice.m4a` to seed an empty voice list at startup.

In **Playground**, choose a saved voice, enter up to 5,000 characters of English text, select **Generate audio**, then play the result. Long transcripts can take several minutes on CPU. The Playground waits up to 30 minutes, including time in the queue. Each request captures the selected recording when the server accepts it and computes fresh audio. The server holds a completed Playground result in memory for one download, for up to five minutes. Changing the selected voice clears the generated player.

Connect your MCP client to `http://127.0.0.1:8000/mcp` over Streamable HTTP. Call `synthesize_speech` with `{"text": "This is a sample transcript."}`. Text must contain 1–300 characters after trimming. The tool uses the most recently saved voice and returns one `audio/wav` block with base64-encoded 16-bit PCM audio. When using Nano or Turbo, the service preserves Chatterbox's watermark. Client support determines whether the audio plays inline or needs to be saved to a file.

The Railway deployment defaults to Qwen3-TTS on a remote GPU. For local installs, `chatterbox-mcp` defaults to [OmniVoice](https://huggingface.co/k2-fsa/OmniVoice) on CPU. You can select the GPU worker with `--model qwen`, select Chatterbox with `--model nano` or `--model turbo`, or run a local model with `--device cuda`. The synthesis queue accepts up to four unfinished requests, including the active request.

OmniVoice uses Whisper Large v3 Turbo to transcribe the reference locally on each request. The first synthesis loads both models and downloads weights if needed. Set `HF_HOME` to change the cache location. Use `HF_HUB_OFFLINE=1` once the weights are cached to run offline. On CPU, expect longer generation times than with Nano.

For private remote access, put the service behind an authenticated HTTPS reverse proxy, keeping the service on loopback. Preserve the external `Host` header and pass the exact public origin to `chatterbox-mcp --origin https://voice.example.com`. Configure the MCP client to authenticate to the proxy. Keep the service data directory private and avoid logging request bodies at the proxy.

### Railway with a Qwen GPU worker

Deploy the checkout using the included Dockerfile. Generate a Railway domain, mount the voice volume at `/data`, and set the health check to `/healthz`. Use one Railway replica because the WebSocket and the synthesis queue live in the same process. Set `QWEN_WORKER_TOKEN` in the Railway service variables to a random secret generated with `openssl rand -hex 32`.

The GPU daemon opens an outbound WebSocket over TLS and reconnects after interruptions. It runs [Qwen3-TTS-12Hz-0.6B-Base](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base) from the [SUP3RMASS1VE/Qwen3-TTS fork](https://github.com/SUP3RMASS1VE/Qwen3-TTS). It clones the saved voice using a speaker embedding from the first 30 seconds of the recording. The backend sends the transcript and a SHA-256 hash of that excerpt. The worker caches up to 32 speaker embeddings in memory and requests the WAV excerpt when its hash is missing, including after a worker restart or eviction. The server and worker negotiate which features they both support during a rolling upgrade. If the daemon is offline, synthesis returns an unavailable error. You can explicitly switch Railway to CPU synthesis by setting `CHATTERBOX_MODEL=omnivoice`.

After downloading a Qwen result, the Playground shows voice similarity to the selected reference on a 0–100 scale. Qwen compares its cached reference embedding with a new embedding from up to 30 seconds of the downloaded WAV. The score is the cosine similarity clamped to 0–1 and scaled to 100. Treat it as an estimate of clone fidelity. A high score can also result from synthetic speech. Scoring requires an updated server and GPU worker. The audio remains playable if the score is unavailable.

On the Linux GPU machine, run the following from a checkout with Python 3.12, `uv`, Git, and a driver that supports CUDA 12.8.

```sh
uv venv --python 3.12 .qwen-worker/venv
git clone https://github.com/SUP3RMASS1VE/Qwen3-TTS.git .qwen-worker/Qwen3-TTS
git -C .qwen-worker/Qwen3-TTS checkout --detach 6989ff16835be83447365180695074953c22651b
uv pip install --python .qwen-worker/venv/bin/python \
  --index https://pypi.org/simple --default-index https://download.pytorch.org/whl/cu128 \
  --index-strategy unsafe-best-match \
  'torch==2.7.0+cu128' 'torchaudio==2.7.0+cu128' -r requirements-qwen-worker.txt
```

Create `.qwen-worker/worker.env` with mode `0600` and fill in the Railway domain and the shared secret.

```dotenv
QWEN_WORKER_URL=wss://your-service.up.railway.app/internal/qwen-worker
QWEN_WORKER_TOKEN=your-shared-secret
```

Start the daemon under the systemd user manager. The first start downloads the model to the local cache before connecting. The transient service restarts after failures. Run the start command again after a reboot.

```sh
systemd-run --user --unit=chatterbox-qwen-worker \
  --property=WorkingDirectory="$PWD" --property=Restart=always --property=RestartSec=10s \
  --property=EnvironmentFile="$PWD/.qwen-worker/worker.env" \
  --setenv=PYTHONPATH="$PWD/src:$PWD/.qwen-worker/Qwen3-TTS" \
  --setenv=HF_HOME="$PWD/.qwen-worker/huggingface" \
  "$PWD/.qwen-worker/venv/bin/python" -m chatterbox_mcp.qwen_worker
```

Check the daemon with `systemctl --user status chatterbox-qwen-worker` and `journalctl --user -u chatterbox-qwen-worker`. Railway's `/healthz` response includes `X-Qwen-Worker: connected` once the worker is online. Generate audio from a saved voice in the Playground to check synthesis. Anyone who can reach the public domain can use the Playground and manage its shared voice library.

Run the Gherkin acceptance tests with a deterministic renderer. The M4A scenarios require FFmpeg and ffprobe.

```sh
pip install -e '.[mcp,bdd]'
python -m behave
```

For an HTTP client, submit the transcript to `POST /speech/jobs` as plain text. Poll the returned `Location` while it responds with `202 Accepted`. A `200 OK` response contains the WAV. Set a 30-minute overall deadline in your client. Use `?voice=<saved-voice-id>` to select a saved voice, or omit it to use the most recently saved voice.

```python
import asyncio
from pathlib import Path

import httpx


async def generate_audio(client):
    response = await client.post(
        "/speech/jobs",
        content="This is a sample transcript.",
        headers={"Content-Type": "text/plain; charset=UTF-8"},
    )
    response.raise_for_status()
    location = response.headers["Location"]
    while response.status_code == 202:
        await asyncio.sleep(1)
        response = await client.get(location)
    response.raise_for_status()
    return response.content


async def main():
    async with httpx.AsyncClient(base_url="http://127.0.0.1:8000", timeout=60) as client:
        wav = await asyncio.wait_for(generate_audio(client), timeout=30 * 60)
    Path("speech.wav").write_bytes(wav)


asyncio.run(main())
```

For a real-model smoke test, upload a speech reference and run this SDK client against the running service. Play `speech.wav`, upload another reference on the landing page, and repeat with the same transcript to check that the voice changes. The client prints the tool-call latency and WAV size.

```python
import asyncio
import base64
from datetime import timedelta
from pathlib import Path
from time import perf_counter

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import AudioContent


async def main():
    async with streamable_http_client("http://127.0.0.1:8000/mcp") as (read, write, _):
        async with ClientSession(read, write) as client:
            await client.initialize()
            start = perf_counter()
            result = await client.call_tool(
                "synthesize_speech",
                {"text": "This is a sample transcript."},
                read_timeout_seconds=timedelta(minutes=30),
            )
            if result.isError:
                raise RuntimeError(result.content)
            audio, = result.content
            assert isinstance(audio, AudioContent) and audio.mimeType == "audio/wav"
            wav = base64.b64decode(audio.data, validate=True)
            Path("speech.wav").write_bytes(wav)
            print(f"{len(wav):,} WAV bytes in {perf_counter() - start:.2f}s")


asyncio.run(main())
```

## Usage

##### Chatterbox-Turbo

```python
import torchaudio as ta
import torch
from chatterbox.tts_turbo import ChatterboxTurboTTS

# Load the Turbo model
model = ChatterboxTurboTTS.from_pretrained(device="cuda")

# Generate with Paralinguistic Tags
text = "Hi there, Sarah here from MochaFone calling you back [chuckle], have you got one minute to chat about the billing issue?"

# Generate audio (requires a reference clip for voice cloning)
wav = model.generate(text, audio_prompt_path="your_10s_ref_clip.wav")

ta.save("test-turbo.wav", wav, model.sr)
```

##### Chatterbox-Nano

Nano shares Turbo's architecture and is loaded through the same `ChatterboxTurboTTS` class by passing `nano=True`:

```python
import torchaudio as ta
import torch
from chatterbox.tts_turbo import ChatterboxTurboTTS

# Load the Nano model (also runs on CPU: device="cpu")
model = ChatterboxTurboTTS.from_pretrained(device="cuda", nano=True)

# Generate with Paralinguistic Tags
text = "Hi there, Sarah here from MochaFone calling you back [chuckle], have you got one minute to chat about the billing issue?"

# Generate audio (requires a reference clip for voice cloning)
wav = model.generate(text, audio_prompt_path="your_10s_ref_clip.wav")

ta.save("test-nano.wav", wav, model.sr)
```

##### Chatterbox and Chatterbox-Multilingual

```python

import torchaudio as ta
from chatterbox.tts import ChatterboxTTS
from chatterbox.mtl_tts import ChatterboxMultilingualTTS

device = "cuda"  # or "cpu" / "mps"

# English example
model = ChatterboxTTS.from_pretrained(device=device)

text = "Ezreal and Jinx teamed up with Ahri, Yasuo, and Teemo to take down the enemy's Nexus in an epic late-game pentakill."
wav = model.generate(text)
ta.save("test-english.wav", wav, model.sr)

# Multilingual V3 examples
multilingual_model = ChatterboxMultilingualTTS.from_pretrained(device=device, t3_model="v3")
# To use the legacy V2 multilingual checkpoint, omit t3_model or pass t3_model="v2".

french_text = "Bonjour, comment ça va? Ceci est le modèle de synthèse vocale multilingue Chatterbox, il prend en charge 23 langues."
wav_french = multilingual_model.generate(french_text, language_id="fr")
ta.save("test-french.wav", wav_french, multilingual_model.sr)

chinese_text = "你好，今天天气真不错，希望你有一个愉快的周末。"
wav_chinese = multilingual_model.generate(chinese_text, language_id="zh")
ta.save("test-chinese.wav", wav_chinese, multilingual_model.sr)

# If you want to synthesize with a different voice, specify the audio prompt
AUDIO_PROMPT_PATH = "YOUR_FILE.wav"
wav = model.generate(text, audio_prompt_path=AUDIO_PROMPT_PATH)
ta.save("test-2.wav", wav, model.sr)
```
See `example_tts.py`, `example_tts_turbo.py`, `example_tts_nano.py`, and `example_vc.py` for more examples.

## Supported Languages
The general-purpose Chatterbox Multilingual model supports the following languages:

Arabic (ar) • Danish (da) • German (de) • Greek (el) • English (en) • Spanish (es) • Finnish (fi) • French (fr) • Hebrew (he) • Hindi (hi) • Italian (it) • Japanese (ja) • Korean (ko) • Malay (ms) • Dutch (nl) • Norwegian (no) • Polish (pl) • Portuguese (pt) • Russian (ru) • Swedish (sv) • Swahili (sw) • Turkish (tr) • Chinese (zh)

## Single Language Pack

The Single Language Pack provides dedicated finetunes for priority languages and regional variants. Use these when you want stronger language-specific behavior, tighter quality control, or dialect-aware generation beyond the general multilingual model.

| Language | Model Card | Demo Space |
| --- | --- | --- |
| Chinese | [ResembleAI/Chatterbox-Multilingual-zh-cmn](https://huggingface.co/ResembleAI/Chatterbox-Multilingual-zh-cmn) | [Demo](https://huggingface.co/spaces/ResembleAI/Chatterbox-Multilingual-TTS-zh-cmn) |
| Latam Spanish | [ResembleAI/Chatterbox-Multilingual-es-mx-latam](https://huggingface.co/ResembleAI/Chatterbox-Multilingual-es-mx-latam) | [Demo](https://huggingface.co/spaces/ResembleAI/Chatterbox-Multilingual-TTS-es-mx-latam) |
| Brazilian Portuguese | [ResembleAI/Chatterbox-Multilingual-pt-br](https://huggingface.co/ResembleAI/Chatterbox-Multilingual-pt-br) | [Demo](https://huggingface.co/spaces/ResembleAI/Chatterbox-Multilingual-TTS-pt-br) |
| Spain Spanish | [ResembleAI/Chatterbox-Multilingual-es-es](https://huggingface.co/ResembleAI/Chatterbox-Multilingual-es-es) | [Demo](https://huggingface.co/spaces/ResembleAI/Chatterbox-Multilingual-TTS-es-es) |
| Portugal Portuguese | [ResembleAI/Chatterbox-Multilingual-pt-pt](https://huggingface.co/ResembleAI/Chatterbox-Multilingual-pt-pt) | [Demo](https://huggingface.co/spaces/ResembleAI/Chatterbox-Multilingual-TTS-pt-pt) |
| Hindi | [ResembleAI/Chatterbox-Multilingual-hi](https://huggingface.co/ResembleAI/Chatterbox-Multilingual-hi) | [Demo](https://huggingface.co/spaces/ResembleAI/Chatterbox-Multilingual-TTS-hi) |

## Original Chatterbox Tips
- **General Use (TTS and Voice Agents):**
  - Ensure that the reference clip matches the specified language tag. Otherwise, language transfer outputs may inherit the accent of the reference clip’s language. To mitigate this, set `cfg_weight` to `0`.
  - The default settings (`exaggeration=0.5`, `cfg_weight=0.5`) work well for most prompts across all languages.
  - If the reference speaker has a fast speaking style, lowering `cfg_weight` to around `0.3` can improve pacing.

- **Expressive or Dramatic Speech:**
  - Try lower `cfg_weight` values (e.g. `~0.3`) and increase `exaggeration` to around `0.7` or higher.
  - Higher `exaggeration` tends to speed up speech; reducing `cfg_weight` helps compensate with slower, more deliberate pacing.


## Built-in PerTh Watermarking for Responsible AI

Every audio file generated by Chatterbox includes [Resemble AI's Perth (Perceptual Threshold) Watermarker](https://github.com/resemble-ai/perth) - imperceptible neural watermarks that survive MP3 compression, audio editing, and common manipulations while maintaining nearly 100% detection accuracy.


## Watermark extraction

You can look for the watermark using the following script.

```python
import perth
import librosa

AUDIO_PATH = "YOUR_FILE.wav"

# Load the watermarked audio
watermarked_audio, sr = librosa.load(AUDIO_PATH, sr=None)

# Initialize watermarker (same as used for embedding)
watermarker = perth.PerthImplicitWatermarker()

# Extract watermark
watermark = watermarker.get_watermark(watermarked_audio, sample_rate=sr)
print(f"Extracted watermark: {watermark}")
# Output: 0.0 (no watermark) or 1.0 (watermarked)
```


## Official Discord

👋 Join us on [Discord](https://discord.gg/rJq9cRJBJ6) and let's build something awesome together!

## Evaluation
Chatterbox Turbo was evaluated using Podonos, a platform for reproducible subjective speech evaluation.

We compared Chatterbox Turbo to competitive TTS systems using Podonos' standardized evaluation suite, focusing on overall preference, naturalness, and expressiveness.

Evaluation reports:
- [Chatterbox Turbo vs ElevenLabs Turbo v2.5](https://podonos.com/resembleai/chatterbox-turbo-vs-elevenlabs-turbo)
- [Chatterbox Turbo vs Cartesia Sonic 3](https://podonos.com/resembleai/chatterbox-turbo-vs-cartesia-sonic3)
- [Chatterbox Turbo vs VibeVoice 7B](https://podonos.com/resembleai/chatterbox-turbo-vs-vibevoice7b)

These evaluations were conducted under identical conditions and are publicly accessible via Podonos.

## Acknowledgements
- [Podonos](https://podonos.com) — for supporting reproducible subjective speech evaluation
- [Cosyvoice](https://github.com/FunAudioLLM/CosyVoice)
- [Real-Time-Voice-Cloning](https://github.com/CorentinJ/Real-Time-Voice-Cloning)
- [HiFT-GAN](https://github.com/yl4579/HiFTNet)
- [Llama 3](https://github.com/meta-llama/llama3)
- [S3Tokenizer](https://github.com/xingchensong/S3Tokenizer)

## Citation
If you find this model useful, please consider citing.
```
@misc{chatterboxtts2025,
  author       = {{Resemble AI}},
  title        = {{Chatterbox-TTS}},
  year         = {2025},
  howpublished = {\url{https://github.com/resemble-ai/chatterbox}},
  note         = {GitHub repository}
}
```
## Disclaimer
Don't use this model to do bad things. Prompts are sourced from freely available data on the internet.
