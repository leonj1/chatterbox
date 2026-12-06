{
  const transcript = document.querySelector('#transcript');
  const generate = document.querySelector('#generate');
  const clear = document.querySelector('#clear');
  const progressPanel = document.querySelector('#playground-progress');
  const progress = progressPanel.querySelector('progress');
  const progressSteps = Array.from(progressPanel.querySelectorAll('li'));
  const feedback = document.querySelector('#playground-feedback');
  const audio = document.querySelector('#playground-audio');
  const similarity = document.querySelector('#playground-similarity');
  const maxCharacters = 5000;
  const generationTimeoutMs = 30 * 60 * 1000;
  const qwenGpuEngine = 'qwen3-tts-gpu';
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
    progressPanel.hidden = true;
    similarity.hidden = true;
    similarity.textContent = '';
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
    setStage(1, job.headers.get('x-speech-engine') === qwenGpuEngine);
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
    return {
      wav: await response.blob(),
      usedQwenGpu: response.headers.get('x-speech-engine') === qwenGpuEngine,
      voiceSimilarity: response.headers.get('x-voice-similarity'),
    };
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
    report('');
    const requestVoiceVersion = voiceVersion;
    function setStage(step, usingQwenGpu = false) {
      if (requestVoiceVersion !== voiceVersion) return;
      progress.value = step;
      progress.setAttribute('aria-valuetext', progressSteps[step]?.textContent ?? 'Complete');
      progressSteps.forEach((label, index) => {
        if (index === step) label.setAttribute('aria-current', 'step');
        else label.removeAttribute('aria-current');
        label.toggleAttribute('data-complete', index < step);
      });
      progressPanel.hidden = false;
      if (step === 1) {
        const engine = usingQwenGpu ? 'Qwen3-TTS on GPU.' : '';
        const timing = length > 300 ? 'Long transcripts can take several minutes.' : '';
        report([engine, timing].filter(Boolean).join(' '));
      }
    }

    generating = true;
    updateControls();
    setStage(0);
    const deadline = AbortSignal.timeout(generationTimeoutMs);
    try {
      const { wav, usedQwenGpu, voiceSimilarity } = await requestAudio(text, selectedVoiceId, deadline, setStage);
      if (requestVoiceVersion === voiceVersion) {
        audio.src = URL.createObjectURL(wav);
        audio.hidden = false;
        setStage(progressSteps.length);
        report(usedQwenGpu ? 'Audio ready to play. Generated with Qwen3-TTS on GPU.' : 'Audio ready to play.');
        if (usedQwenGpu) {
          similarity.hidden = false;
          similarity.textContent = voiceSimilarity === null
            ? 'Voice similarity unavailable.'
            : `Voice similarity to selected reference: ${voiceSimilarity}/100`;
        }
      }
    } catch (error) {
      if (requestVoiceVersion === voiceVersion) {
        progressPanel.hidden = true;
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
