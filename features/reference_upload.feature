Feature: Manage the active reference recording on the landing page

  Scenario: Upload, replace, and remove the reference recording
    When the operator opens the landing page
    Then the page shows a WAV and M4A file picker and an audio preview
    When the operator uploads the first reference recording
    Then the browser can retrieve the first recording for playback
    When the operator uploads the second reference recording
    And the service restarts
    Then the browser can retrieve the second recording for playback
    When the operator removes the reference recording
    And the service restarts
    Then no reference is available for playback
    When the client calls synthesize_speech with the transcript "Hello from Chatterbox."
    Then the MCP tool returns an error mentioning "Upload a reference recording"

  Scenario: Accept a 60-second WAV recording
    When the operator uploads the 60-second reference recording
    Then the browser can retrieve the 60-second recording for playback

  Scenario Outline: Use an M4A upload for playback and speech synthesis
    Given the operator uploaded the first reference recording
    When the operator uploads an M4A recording of <seconds> seconds as <media_type>
    And the service restarts
    Then the saved recording plays as <seconds> seconds of PCM WAV
    When the Playground submits the transcript "Hello from the M4A reference."
    Then the Playground receives playable PCM WAV audio
    And the renderer received the transcript "Hello from the M4A reference." and the converted recording
    When the client calls synthesize_speech with the transcript "Hello from MCP."
    Then the call returns one playable PCM WAV audio block with MIME type audio/wav
    And the renderer received the transcript "Hello from MCP." and the converted recording

    Examples:
      | seconds | media_type  |
      | 6       | audio/mp4   |
      | 31      | audio/mp4   |
      | 60      | audio/x-m4a |

  Scenario: Accept a nine-second M4A with stale duration metadata
    When the operator uploads a 9-second M4A whose header reports 3 seconds
    Then the HTTP response status is 204
    And the saved recording contains approximately 9 seconds of playable PCM WAV
    When the Playground submits the transcript "Hello from the recovered reference."
    Then the Playground receives playable PCM WAV audio
    And the renderer received the transcript "Hello from the recovered reference." and the converted recording

  Scenario: Determine that an M4A is too long from its decoded audio
    Given the operator uploaded the first reference recording
    When the operator uploads a 61-second M4A whose header reports 9 seconds
    Then the upload is rejected with HTTP 422
    And the Playground error mentions "Choose a recording between 6 and 60 seconds long. Found 61.000 seconds of audio."
    And the browser can retrieve the first recording for playback

  Scenario Outline: Reject an M4A replacement that cannot be used
    Given the operator uploaded the first reference recording
    When the operator attempts to replace it with <kind> M4A audio
    Then the upload is rejected with HTTP 422
    And the browser can retrieve the first recording for playback

    Examples:
      | kind      |
      | malformed |
      | 5-second  |
      | 61-second |

  Scenario Outline: Reject an invalid replacement and keep the current recording
    Given the operator uploaded the first reference recording
    When the operator uploads a <kind> replacement
    Then the upload is rejected with HTTP <status>
    And the browser can retrieve the first recording for playback

    Examples:
      | kind      | status |
      | malformed | 422    |
      | short     | 422    |
      | long      | 422    |
      | truncated | 422    |
      | oversized | 413    |

  Scenario: Reject untrusted Host and Origin headers
    Given the operator uploaded the first reference recording
    When a request to the MCP endpoint uses an untrusted Host header
    Then the HTTP response status is 421
    When a request tries to delete the recording from an untrusted Origin
    Then the HTTP response status is 403
    And the browser can retrieve the first recording for playback
