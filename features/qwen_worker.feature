@qwen
Feature: Synthesize speech through the Qwen GPU worker

  Scenario: Authenticate workers and keep one connection
    When a worker tries to connect with no token
    And a worker tries to connect with the wrong token
    Given the Qwen worker connects
    When a worker tries to connect with the right token while a worker is connected

  Scenario: Route Playground and MCP requests with their saved voice selection
    Given the Qwen worker connects
    And the operator uploaded the first reference recording
    And the operator uploaded the second reference recording
    When the Playground selects the first recording
    And the browser starts a speech job with the transcript "Use the selected voice."
    And the Qwen worker receives the first recording and returns audio
    Then the speech job returns playable PCM WAV audio
    When an MCP client starts a call with the transcript "Use the latest voice."
    And the Qwen worker receives the second recording and returns audio
    Then the MCP call finishes
    And the call returns one playable PCM WAV audio block with MIME type audio/wav
    And the renderer was never called

  Scenario: Send reference audio only when the worker is missing its speaker embedding
    Given a Qwen worker with an empty reference cache connects
    And the operator uploaded the first reference recording
    When the browser starts a speech job with the transcript "Cache the first voice."
    And the Qwen worker handles a cache miss for the first recording and returns audio
    Then the speech job returns playable PCM WAV audio
    When an MCP client starts a call with the transcript "Reuse the first voice."
    And the Qwen worker handles a cache hit for the first recording and returns audio
    Then the MCP call finishes
    And the call returns one playable PCM WAV audio block with MIME type audio/wav
    When the operator uploads the second reference recording
    And the browser starts a speech job with the transcript "Use a different voice."
    And the Qwen worker handles a cache miss for the second recording and returns audio
    Then the speech job returns playable PCM WAV audio
    When the Qwen worker disconnects
    And a Qwen worker with an empty reference cache reconnects
    And the browser starts a speech job with the transcript "Cache the latest voice again."
    And the Qwen worker handles a cache miss for the second recording and returns audio
    Then the speech job returns playable PCM WAV audio

  Scenario: Surface inference and connection failures and recover on reconnect
    Given the operator uploaded the first reference recording
    When the Playground submits the transcript "The worker is offline."
    Then the Playground error mentions "Qwen GPU worker is offline"
    Given the Qwen worker connects
    When the browser starts a speech job with the transcript "The model raises an error."
    And the Qwen worker reports a synthesis failure
    Then the speech job ends with HTTP 503
    And the Playground error mentions "Qwen synthesis failed"
    When the browser starts a speech job with the transcript "The connection drops."
    And the Qwen worker disconnects during synthesis
    Then the speech job ends with HTTP 503
    And the Playground error mentions "Qwen GPU worker is offline"
    When the Qwen worker reconnects
    And the browser starts a speech job with the transcript "Synthesis is available again."
    And the Qwen worker receives the first recording and returns audio
    Then the speech job returns playable PCM WAV audio

  Scenario: Return the voice similarity score with the Playground WAV
    Given a Qwen worker that supports voice similarity connects
    And the operator uploaded the first reference recording
    And the operator uploaded the second reference recording
    When the Playground selects the first recording
    And the browser starts a speech job with the transcript "Compare with the selected voice."
    And the scoring worker receives the first recording and returns audio with a score of 82
    Then a HEAD request can check that the speech job is ready
    And the speech job returns playable PCM WAV audio
    And the audio response includes a voice similarity score of 82
    When the browser starts a speech job with the transcript "The scoring pass fails."
    And the scoring worker reuses the first recording and returns audio without a score
    Then the speech job returns playable PCM WAV audio
    And the audio response omits the voice similarity score
    When an MCP client starts a call with the transcript "Generate without scoring."
    And the scoring worker receives the second recording and returns audio without scoring
    Then the MCP call finishes
    And the call returns one playable PCM WAV audio block with MIME type audio/wav
