const recording = document.querySelector('#recording');
const save = document.querySelector('#save');
const remove = document.querySelector('#remove');
const preview = document.querySelector('#preview');
const activeState = document.querySelector('#active-state');
const feedback = document.querySelector('#feedback');
const referencePath = '/reference';
const maxBytes = 10 * 1024 * 1024;
const uploadTypes = new Map([['wav', 'audio/wav'], ['m4a', 'audio/mp4']]);
let previewUrl;
let referenceVersion = 0;
let updatingReference = false;

document.querySelector('#endpoint').textContent = new URL('/mcp', location.href).href;

function showPreview(blob) {
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = blob ? URL.createObjectURL(blob) : undefined;
  if (previewUrl) {
    preview.src = previewUrl;
  } else {
    preview.removeAttribute('src');
    preview.load();
  }
  preview.hidden = !previewUrl;
  remove.hidden = !previewUrl;
  activeState.textContent = previewUrl ? 'This recording is used for new speech requests.' : 'No recording uploaded yet.';
  save.textContent = previewUrl ? 'Replace recording' : 'Upload recording';
}

function message(text, isError = false) {
  feedback.textContent = text;
  feedback.dataset.error = isError;
}

function setBusy(busy) {
  updatingReference = busy;
  recording.disabled = busy;
  save.disabled = busy || recording.files.length === 0;
  remove.disabled = busy;
  document.dispatchEvent(new Event('referencechange'));
}

function referenceChanged() {
  referenceVersion += 1;
  document.dispatchEvent(new Event('referencechange'));
}

async function refreshPreview() {
  const response = await fetch(referencePath, {
    cache: 'no-store',
    signal: AbortSignal.timeout(15000),
  });
  if (response.status === 404) {
    showPreview();
  } else if (response.ok) {
    showPreview(await response.blob());
  } else {
    throw new Error(await response.text());
  }
}

recording.addEventListener('change', () => {
  message(recording.files.length
    ? 'Upload the selected recording now or select Generate audio to use it.'
    : '');
  setBusy(false);
});

async function uploadRecording(report = message) {
  const file = recording.files[0];
  if (!file) return false;
  message('');
  const mediaType = uploadTypes.get(file.name.toLowerCase().split('.').pop());
  if (!mediaType) {
    report('Choose a WAV or M4A file.', true);
    return false;
  }
  if (file.size > maxBytes) {
    report('Choose a WAV or M4A file of 10 MiB or less.', true);
    return false;
  }
  const replaced = Boolean(previewUrl);
  setBusy(true);
  report('Uploading the selected recording…');
  try {
    const response = await fetch(referencePath, {
      method: 'PUT',
      headers: { 'Content-Type': mediaType },
      body: file,
    });
    if (response.status !== 204) {
      const detail = !response.ok && response.headers.get('content-type')?.startsWith('text/plain')
        ? (await response.text()).trim()
        : '';
      const fallback = response.ok
        ? 'The server did not confirm the upload. Reload the page and try again.'
        : `Upload failed (HTTP ${response.status}). Try again.`;
      report(detail || fallback, true);
      return false;
    }
    recording.value = '';
    referenceChanged();
    message(replaced ? 'Recording replaced.' : 'Recording uploaded.');
    try {
      await refreshPreview();
    } catch {
      showPreview();
      activeState.textContent = 'Could not load the saved recording. Reload the page to try again.';
    }
    return true;
  } catch {
    report('Could not reach the server to upload the recording. Check your connection and try again.', true);
    return false;
  } finally {
    setBusy(false);
  }
}

save.addEventListener('click', () => uploadRecording());

remove.addEventListener('click', async () => {
  setBusy(true);
  message('Removing recording…');
  try {
    const response = await fetch(referencePath, { method: 'DELETE' });
    if (!response.ok) throw new Error(await response.text());
    showPreview();
    referenceChanged();
    message('Recording removed.');
    recording.disabled = false;
    recording.focus();
  } catch (error) {
    message(error.message || 'Removal failed. Try again.', true);
  } finally {
    setBusy(false);
  }
});

refreshPreview().catch(() => {
  activeState.textContent = 'Could not load the active recording. Reload the page to try again.';
}).finally(() => setBusy(false));
