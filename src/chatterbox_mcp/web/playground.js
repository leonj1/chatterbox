{
  const transcript = document.querySelector('#transcript');
  const generate = document.querySelector('#generate');
  const clear = document.querySelector('#clear');
  const progress = document.querySelector('#playground-progress');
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

  async function requestAudio(text, voice, deadline, setStage) {
    const query = new URLSearchParams({ voice });
    const job = await fetch(`/speech/jobs?${query}`, {
      method: 'POST',
      cache: 'no-store',
      headers: { 'Content-Type': 'text/plain; charset=UTF-8' },
      body: text,
      signal: AbortSignal.any([deadline, AbortSignal.timeout(30000)]),
    });
    if (job.status !== 202) throw await responseError(job);
    const result = job.headers.get('location');
    if (!result?.startsWith('/speech/jobs/')) {
      throw new Error('Could not find the audio result. Try again.');
    }
    setStage(1);
    const fetchResult = method => fetch(result, {
      method,
      cache: 'no-store',
      signal: AbortSignal.any([deadline, AbortSignal.timeout(60000)]),
    });
    let status;
    do {
      await new Promise(resolve => setTimeout(resolve, 1000));
      status = await fetchResult('HEAD');
    } while (status.status === 202);

    if (status.ok) setStage(2);
    const response = await fetchResult('GET');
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
      progress.hidden = true;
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
    const stages = [
      'Sending request…',
      length > 300 ? 'Generating audio… Long transcripts can take several minutes.' : 'Generating audio…',
      'Downloading audio…',
    ];
    function setStage(step) {
      if (requestVoiceVersion !== voiceVersion) return;
      progress.value = step;
      progress.setAttribute('aria-valuetext', stages[step]);
      progress.hidden = false;
      report(stages[step]);
    }

    generating = true;
    updateControls();
    setStage(0);
    const deadline = AbortSignal.timeout(generationTimeoutMs);
    try {
      const wav = await requestAudio(text, selectedVoiceId, deadline, setStage);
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
      progress.hidden = true;
      if (requestVoiceVersion !== voiceVersion) {
        report('Voice changed. Generate audio again.');
      }
      updateControls();
    }
  });
}
