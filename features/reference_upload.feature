Feature: Manage saved reference recordings on the landing page

  Scenario: Save multiple recordings and remove them individually
    When the operator opens the landing page
    Then the page shows a WAV and M4A file picker and an audio preview
    When the operator uploads the first reference recording
    Then the browser can retrieve the first recording for playback
    When the operator uploads the second reference recording
    And the service restarts
    Then the browser can retrieve the second recording for playback
    And the browser can retrieve the first recording for playback
    When the operator removes the second recording
    Then the browser can retrieve the first recording for playback
    When the operator removes the default reference recording
    And the service restarts
    Then no reference is available for playback
    When the client calls synthesize_speech with the transcript "Hello from Chatterbox."
    Then the MCP tool returns an error mentioning "Upload a reference recording"

  Scenario: Keep an existing recording available when upgrading to the voice list
    Given the service data directory contains a recording from the previous version
    When the service restarts
    Then the browser can retrieve the first recording for playback
    When the operator uploads the second reference recording
    Then the browser can retrieve the first recording for playback
    And the browser can retrieve the second recording for playback

  Scenario Outline: Accept WAV recordings shorter and longer than the previous duration limits
    When the operator uploads the <length> reference recording
    Then the browser can retrieve the <length> recording for playback

    Examples:
      | length    |
      | 5-second  |
      | 75-second |

  Scenario Outline: Use an M4A upload for playback and speech synthesis
    Given the operator uploaded the first reference recording
    When the operator uploads an M4A recording of <seconds> seconds as <media_type>
    And the service restarts
    Then the saved recording plays as <seconds> seconds of PCM WAV
    And the browser can retrieve the first recording for playback
    When the Playground selects the converted recording
    And the Playground submits the transcript "Hello from the M4A reference."
    Then the Playground receives playable PCM WAV audio
    And the renderer received the transcript "Hello from the M4A reference." and the converted recording
    When the client calls synthesize_speech with the transcript "Hello from MCP."
    Then the call returns one playable PCM WAV audio block with MIME type audio/wav
    And the renderer received the transcript "Hello from MCP." and the converted recording

    Examples:
      | seconds | media_type  |
      | 5       | audio/mp4   |
      | 31      | audio/mp4   |
      | 75      | audio/x-m4a |
      | 225     | audio/mp4   |

  Scenario: Accept a nine-second M4A with stale duration metadata
    When the operator uploads a 9-second M4A whose header reports 3 seconds
    Then the HTTP response status is 204
    And the saved recording contains approximately 9 seconds of playable PCM WAV
    When the Playground submits the transcript "Hello from the recovered reference."
    Then the Playground receives playable PCM WAV audio
    And the renderer received the transcript "Hello from the recovered reference." and the converted recording

  Scenario: Keep the full audio of a long M4A with stale duration metadata
    When the operator uploads a 75-second M4A whose header reports 9 seconds
    Then the HTTP response status is 204
    And the saved recording contains approximately 75 seconds of playable PCM WAV

  Scenario: Reject a malformed M4A upload and keep the saved recording
    Given the operator uploaded the first reference recording
    When the operator uploads malformed M4A audio
    Then the upload is rejected with HTTP 422
    And the browser can retrieve the first recording for playback

  Scenario Outline: Reject an invalid upload and keep the saved recording
    Given the operator uploaded the first reference recording
    When the operator uploads a <kind> WAV file
    Then the upload is rejected with HTTP <status>
    And the browser can retrieve the first recording for playback

    Examples:
      | kind      | status |
      | malformed | 422    |
      | empty     | 422    |
      | truncated | 422    |
      | oversized | 413    |

  Scenario: Reject untrusted Host and Origin headers
    Given the operator uploaded the first reference recording
    When a request to the MCP endpoint uses an untrusted Host header
    Then the HTTP response status is 421
    When a request tries to delete the recording from an untrusted Origin
    Then the HTTP response status is 403
    And the browser can retrieve the first recording for playback
