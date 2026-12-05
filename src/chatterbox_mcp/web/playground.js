{
  const playground = document.querySelector('#playground-form');
  const transcript = document.querySelector('#transcript');
  const generate = document.querySelector('#generate');
  const feedback = document.querySelector('#playground-feedback');
  const audio = document.querySelector('#playground-audio');

  function setGenerating(generating) {
    transcript.readOnly = generating;
    generate.disabled = generating || !transcript.value.trim();
    generate.textContent = generating ? 'Generating…' : 'Generate audio';
  }

  function report(text, isError = false) {
    feedback.textContent = text;
    feedback.dataset.error = isError;
  }

  transcript.disabled = false;
  setGenerating(false);
  transcript.addEventListener('input', () => setGenerating(false));

  playground.addEventListener('submit', async event => {
    event.preventDefault();
    const text = transcript.value.trim();
    if (generate.disabled) return;
    if (Array.from(text).length > 300) {
      report('Enter up to 300 characters of text.', true);
      return;
    }

    if (audio.hasAttribute('src')) {
      URL.revokeObjectURL(audio.src);
      audio.removeAttribute('src');
      audio.load();
      audio.hidden = true;
    }
    setGenerating(true);
    report('Generating audio…');
    try {
      const response = await fetch('/speech', {
        method: 'POST',
        headers: { 'Content-Type': 'text/plain; charset=UTF-8' },
        body: text,
      });
      if (!response.ok || response.headers.get('content-type') !== 'audio/wav') {
        const error = response.headers.get('content-type')?.startsWith('text/plain')
          ? await response.text()
          : 'Could not generate audio. Try again.';
        throw new Error(error);
      }
      audio.src = URL.createObjectURL(await response.blob());
      audio.hidden = false;
      report('Audio ready to play.');
    } catch (error) {
      report(error.message || 'Could not generate audio. Try again.', true);
    } finally {
      setGenerating(false);
    }
  });
}
