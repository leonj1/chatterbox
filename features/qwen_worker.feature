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
