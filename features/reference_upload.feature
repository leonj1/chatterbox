Feature: Manage the active reference recording on the landing page

  Scenario: Upload, replace, and remove the reference recording
    When the operator opens the landing page
    Then the page shows a WAV file picker and an audio preview
    When the operator uploads the first reference recording
    Then the browser can retrieve the first recording for playback
    When the operator uploads the second reference recording
    And the service restarts
    Then the browser can retrieve the second recording for playback
    When the operator removes the reference recording
    And the service restarts
    Then no reference is available for playback
    When the client calls synthesize_speech with the transcript "Hello from Chatterbox."
    Then the MCP tool returns an error mentioning "Upload a reference WAV"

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
