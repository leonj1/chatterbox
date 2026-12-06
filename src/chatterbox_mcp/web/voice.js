const recording = document.querySelector('#recording');
const voiceSelect = document.querySelector('#voice');
const remove = document.querySelector('#remove');
const preview = document.querySelector('#preview');
const previewState = document.querySelector('#preview-state');
const voiceFeedback = document.querySelector('#feedback');
const voicesPath = '/voices';
const maxBytes = 10 * 1024 * 1024;
const uploadTypes = new Map([['wav', 'audio/wav'], ['m4a', 'audio/mp4']]);
let voices = [];
let selectedVoiceId = '';
let voiceVersion = 0;
let updatingVoices = true;
let previewRequest;

const mcpEndpoint = new URL('/mcp', location.origin).href;
for (const element of document.querySelectorAll('[data-mcp-endpoint]')) {
  element.textContent = mcpEndpoint;
}

function showPreview(blob) {
  if (preview.hasAttribute('src')) URL.revokeObjectURL(preview.src);
  if (blob) {
    preview.src = URL.createObjectURL(blob);
  } else {
    preview.removeAttribute('src');
    preview.load();
  }
  preview.hidden = !blob;
}

function message(text, isError = false) {
  voiceFeedback.textContent = text;
  voiceFeedback.dataset.error = isError;
}

function setVoiceBusy(busy) {
  updatingVoices = busy;
  recording.disabled = busy;
  voiceSelect.disabled = busy || voices.length === 0;
  remove.disabled = busy;
  document.dispatchEvent(new Event('voicechange'));
}

async function loadPreview(voice) {
  previewRequest?.abort();
  showPreview();
  remove.hidden = !voice;
  previewState.textContent = voice ? voice.name : 'No recordings uploaded yet.';
  if (!voice) return;

  const request = new AbortController();
  previewRequest = request;
  try {
    const response = await fetch(`${voicesPath}/${voice.id}`, {
      cache: 'no-store',
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(30000)]),
    });
    if (!response.ok) throw new Error();
    const wav = await response.blob();
    if (!request.signal.aborted) showPreview(wav);
  } catch {
    if (!request.signal.aborted) {
      previewState.textContent = `${voice.name} · Could not load the recording for playback.`;
    }
  }
}

function selectVoice(id) {
  const changed = selectedVoiceId !== id;
  selectedVoiceId = id;
  voiceSelect.value = id;
  loadPreview(voices.find(voice => voice.id === id));
  if (changed) {
    voiceVersion += 1;
    document.dispatchEvent(new Event('voicechange'));
  }
}

function showVoices(id = voices[0]?.id || '') {
  voiceSelect.replaceChildren(...voices.map(voice => new Option(voice.name, voice.id)));
  if (!voices.length) voiceSelect.add(new Option('Upload a recording to choose a voice', ''));
  selectVoice(id);
}

async function responseMessage(response, fallback) {
  if (!response.ok && response.headers.get('content-type')?.startsWith('text/plain')) {
    return (await response.text()).trim() || fallback;
  }
  return fallback;
}

recording.addEventListener('change', async () => {
  const file = recording.files[0];
  if (!file) return;
  recording.value = '';
  const mediaType = uploadTypes.get(file.name.toLowerCase().split('.').pop());
  if (!mediaType) {
    message('Choose a WAV or M4A file.', true);
    return;
  }
  if (file.size > maxBytes) {
    message('Choose a WAV or M4A file of 10 MiB or less.', true);
    return;
  }

  setVoiceBusy(true);
  message(`Uploading ${file.name}…`);
  try {
    const query = new URLSearchParams({ name: file.name });
    const response = await fetch(`${voicesPath}?${query}`, {
      method: 'POST',
      headers: { 'Content-Type': mediaType },
      body: file,
    });
    if (response.status !== 201) {
      message(await responseMessage(response, `Could not save the recording (HTTP ${response.status}).`), true);
      return;
    }
    const voice = await response.json();
    voices.unshift(voice);
    showVoices(voice.id);
    message(`${voice.name} added to your voices.`);
  } catch {
    message('Could not confirm the upload. Check your connection and reload to see saved voices.', true);
  } finally {
    setVoiceBusy(false);
  }
});

voiceSelect.addEventListener('change', () => selectVoice(voiceSelect.value));

remove.addEventListener('click', async () => {
  const id = selectedVoiceId;
  setVoiceBusy(true);
  message('Removing recording…');
  try {
    const response = await fetch(`${voicesPath}/${id}`, { method: 'DELETE' });
    if (!response.ok && response.status !== 404) {
      message(await responseMessage(response, 'Could not remove the recording. Try again.'), true);
      return;
    }
    voices = voices.filter(voice => voice.id !== id);
    showVoices();
    message('Recording removed.');
  } catch {
    message('Could not remove the recording. Check your connection and try again.', true);
  } finally {
    setVoiceBusy(false);
    (voices.length ? voiceSelect : recording).focus();
  }
});

async function loadVoices() {
  try {
    const response = await fetch(voicesPath, { cache: 'no-store', signal: AbortSignal.timeout(15000) });
    if (!response.ok) throw new Error();
    voices = await response.json();
    showVoices();
  } catch {
    voiceSelect.replaceChildren(new Option('Could not load saved voices', ''));
    previewState.textContent = 'Could not load saved voices. Reload the page to try again.';
  } finally {
    setVoiceBusy(false);
  }
}

loadVoices();
