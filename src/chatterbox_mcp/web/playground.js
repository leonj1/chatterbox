{
  const transcript = document.querySelector('#transcript');
  const generate = document.querySelector('#generate');
  const clear = document.querySelector('#clear');
  const feedback = document.querySelector('#playground-feedback');
  const audio = document.querySelector('#playground-audio');
  const maxCharacters = 5000;
  const generationTimeoutMs = 30 * 60 * 1000;
  let generating = false;
  let lastVoiceVersion = voiceVersion;

  function updateControls() {
    const busy = generating || updatingVoices;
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

  async function requestAudio(text, voice, deadline) {
    const query = new URLSearchParams({ voice });
    let response = await fetch(`/speech/jobs?${query}`, {
      method: 'POST',
      cache: 'no-store',
      headers: { 'Content-Type': 'text/plain; charset=UTF-8' },
      body: text,
      signal: AbortSignal.any([deadline, AbortSignal.timeout(30000)]),
    });
    if (response.status !== 202) throw await responseError(response);
    const result = response.headers.get('location');
    if (!result?.startsWith('/speech/jobs/')) {
      throw new Error('Could not find the audio result. Try again.');
    }
    do {
      await new Promise(resolve => setTimeout(resolve, 1000));
      response = await fetch(result, {
        cache: 'no-store',
        signal: AbortSignal.any([deadline, AbortSignal.timeout(60000)]),
      });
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
  document.addEventListener('voicechange', () => {
    if (lastVoiceVersion !== voiceVersion) {
      lastVoiceVersion = voiceVersion;
      clearAudio();
      report(generating ? 'Voice changed. Generate again when the current request finishes.' : '');
    }
    updateControls();
  });

  generate.addEventListener('click', async () => {
    const text = transcript.value.trim();
    if (generate.disabled) return;
    if (!selectedVoiceId) {
      report('Upload a recording, then choose a voice to generate audio.', true);
      return;
    }
    const length = Array.from(text).length;
    if (length > maxCharacters) {
      report('Enter up to 5,000 characters of text.', true);
      return;
    }

    clearAudio();
    const requestVoiceVersion = voiceVersion;
    generating = true;
    updateControls();
    report(length > 300
      ? 'Generating audio… Long transcripts can take several minutes.'
      : 'Generating audio…');
    const deadline = AbortSignal.timeout(generationTimeoutMs);
    try {
      const wav = await requestAudio(text, selectedVoiceId, deadline);
      if (requestVoiceVersion === voiceVersion) {
        audio.src = URL.createObjectURL(wav);
        audio.hidden = false;
        report('Audio ready to play.');
      }
    } catch (error) {
      if (requestVoiceVersion === voiceVersion) {
        report(deadline.aborted
          ? 'Audio generation did not finish within 30 minutes.'
          : error.message || 'Could not generate audio. Try again.', true);
      }
    } finally {
      generating = false;
      if (requestVoiceVersion !== voiceVersion) {
        report('Voice changed. Generate audio again.');
      }
      updateControls();
    }
  });
}
