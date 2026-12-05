{
  const transcript = document.querySelector('#transcript');
  const generate = document.querySelector('#generate');
  const clear = document.querySelector('#clear');
  const feedback = document.querySelector('#playground-feedback');
  const audio = document.querySelector('#playground-audio');
  const maxCharacters = 5000;
  let generating = false;
  let currentReferenceVersion = referenceVersion;

  function updateControls() {
    const busy = generating || updatingReference;
    transcript.readOnly = busy;
    generate.disabled = busy || !transcript.value.trim();
    generate.textContent = generating ? 'Generating…' : 'Generate audio';
    clear.disabled = busy || !transcript.value;
  }

  function report(text, isError = false) {
    feedback.textContent = text;
    feedback.dataset.error = isError;
  }

  function clearAudio() {
    if (audio.hasAttribute('src')) {
      URL.revokeObjectURL(audio.src);
      audio.removeAttribute('src');
      audio.load();
      audio.hidden = true;
    }
  }

  async function responseError(response) {
    return new Error(response.headers.get('content-type')?.startsWith('text/plain')
      ? await response.text()
      : 'Could not generate audio. Try again.');
  }

  async function requestAudio(text) {
    let response = await fetch('/speech/jobs', {
      method: 'POST',
      cache: 'no-store',
      headers: { 'Content-Type': 'text/plain; charset=UTF-8' },
      body: text,
      signal: AbortSignal.timeout(30000),
    });
    if (response.status !== 202) throw await responseError(response);
    const result = response.headers.get('location');
    if (!result?.startsWith('/speech/jobs/')) {
      throw new Error('Could not find the audio result. Try again.');
    }
    do {
      await new Promise(resolve => setTimeout(resolve, 1000));
      response = await fetch(result, { cache: 'no-store', signal: AbortSignal.timeout(60000) });
    } while (response.status === 202);

    if (!response.ok || !response.headers.get('content-type')?.startsWith('audio/wav')) {
      throw await responseError(response);
    }
    return response.blob();
  }

  function transcriptChanged() {
    clearAudio();
    report('');
    updateControls();
  }

  transcript.disabled = false;
  updateControls();
  transcript.addEventListener('input', transcriptChanged);
  clear.addEventListener('click', () => {
    transcript.value = '';
    transcript.focus();
    transcriptChanged();
  });
  document.addEventListener('referencechange', () => {
    if (currentReferenceVersion !== referenceVersion) {
      currentReferenceVersion = referenceVersion;
      clearAudio();
      report(generating ? 'Reference changed. Generate again when the current request finishes.' : '');
    }
    updateControls();
  });

  generate.addEventListener('click', async () => {
    const text = transcript.value.trim();
    if (generate.disabled) return;
    const length = Array.from(text).length;
    if (length > maxCharacters) {
      report('Enter up to 5,000 characters of text.', true);
      return;
    }

    clearAudio();
    if (recording.files.length) {
      report('Uploading the selected recording…');
      if (!await uploadRecording()) {
        report('Could not use the selected recording. See the upload message above.', true);
        return;
      }
    }

    const requestReferenceVersion = referenceVersion;
    generating = true;
    updateControls();
    report(length > 300
      ? 'Generating audio… Long transcripts can take several minutes.'
      : 'Generating audio…');
    try {
      const wav = await requestAudio(text);
      if (requestReferenceVersion === referenceVersion) {
        audio.src = URL.createObjectURL(wav);
        audio.hidden = false;
        report('Audio ready to play.');
      }
    } catch (error) {
      if (requestReferenceVersion === referenceVersion) {
        report(error.message || 'Could not generate audio. Try again.', true);
      }
    } finally {
      generating = false;
      if (requestReferenceVersion !== referenceVersion) {
        report('Reference changed. Generate audio again.');
      }
      updateControls();
    }
  });
}
