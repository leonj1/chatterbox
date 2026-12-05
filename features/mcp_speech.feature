Feature: Generate speech from a transcript over MCP
  An MCP client can use the operator's uploaded recording as the voice for a transcript.

  Scenario: Submit a transcript and receive playable audio
    Given the operator uploaded the first reference recording
    When an MCP client connects to /mcp and lists tools
    Then it discovers synthesize_speech with a required text argument
    When the client calls synthesize_speech with the transcript "Hello from Chatterbox."
    Then the call returns one playable PCM WAV audio block with MIME type audio/wav
    And the renderer received the transcript "Hello from Chatterbox." and the first recording

  Scenario: Request speech before uploading a reference
    When the client calls synthesize_speech with the transcript "Hello from Chatterbox."
    Then the MCP tool returns an error mentioning "Upload a reference recording"
    And the renderer was never called

  Scenario Outline: Reject an invalid transcript
    Given the operator uploaded the first reference recording
    When the client calls synthesize_speech with a <kind> transcript
    Then the MCP tool returns an error mentioning "1–300 characters"
    And the renderer was never called

    Examples:
      | kind            |
      | whitespace-only |
      | 301-character   |

  Scenario: Trim the transcript before passing it to the renderer
    Given the operator uploaded the first reference recording
    When the client calls synthesize_speech with the transcript "  Hello from Chatterbox.  "
    Then the call returns one playable PCM WAV audio block with MIME type audio/wav
    And the renderer received the transcript "Hello from Chatterbox." and the first recording

  Scenario: Return an actionable error when the renderer fails
    Given the operator uploaded the first reference recording
    And the renderer is unavailable
    When the client calls synthesize_speech with the transcript "Hello from Chatterbox."
    Then the MCP tool returns an error mentioning "Check the model cache"
    And there is no private synthesis snapshot left on disk

  Scenario: Bound the queue and keep the current recording stable while rendering
    Given the operator uploaded the first reference recording
    And the renderer is still processing an MCP call
    When the operator uploads the second reference recording
    And the client calls synthesize_speech with the transcript "Please speak this next."
    Then the MCP tool returns an error mentioning "queue is full"
    When the renderer finishes its first call
    Then the call returns one playable PCM WAV audio block with MIME type audio/wav
    And the renderer used the first recording throughout that call
    And there is no private synthesis snapshot left on disk
    When the client calls synthesize_speech with the transcript "Please speak this next."
    Then the call returns one playable PCM WAV audio block with MIME type audio/wav
    And the renderer received the transcript "Please speak this next." and the second recording
