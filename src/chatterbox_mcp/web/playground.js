{
  const transcript = document.querySelector('#transcript');
  const generate = document.querySelector('#generate');
  const feedback = document.querySelector('#playground-feedback');
  const audio = document.querySelector('#playground-audio');
  const maxCharacters = 5000;

  function setGenerating(generating) {
    transcript.readOnly = generating;
    generate.disabled = generating || !transcript.value.trim();
    generate.textContent = generating ? 'Generating…' : 'Generate audio';
  }

  function report(text, isError = false) {
    feedback.textContent = text;
    feedback.dataset.error = isError;
  }

  async function responseError(response) {
    return new Error(response.headers.get('content-type')?.startsWith('text/plain')
      ? await response.text()
      : 'Could not generate audio. Try again.');
  }

  async function requestAudio(text) {
    let response = await fetch('/speech/jobs', {
      method: 'POST',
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
      response = await fetch(result, { signal: AbortSignal.timeout(60000) });
    } while (response.status === 202);

    if (!response.ok || !response.headers.get('content-type')?.startsWith('audio/wav')) {
      throw await responseError(response);
    }
    return response.blob();
  }

  transcript.disabled = false;
  setGenerating(false);
  transcript.addEventListener('input', () => setGenerating(false));

  generate.addEventListener('click', async () => {
    const text = transcript.value.trim();
    if (generate.disabled) return;
    const length = Array.from(text).length;
    if (length > maxCharacters) {
      report('Enter up to 5,000 characters of text.', true);
      return;
    }

    if (audio.hasAttribute('src')) {
      URL.revokeObjectURL(audio.src);
      audio.removeAttribute('src');
      audio.load();
      audio.hidden = true;
    }
    setGenerating(true);
    report(length > 300
      ? 'Generating audio… Long transcripts can take several minutes.'
      : 'Generating audio…');
    try {
      audio.src = URL.createObjectURL(await requestAudio(text));
      audio.hidden = false;
      report('Audio ready to play.');
    } catch (error) {
      report(error.message || 'Could not generate audio. Try again.', true);
    } finally {
      setGenerating(false);
    }
  });
}
