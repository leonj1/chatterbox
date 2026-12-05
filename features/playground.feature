Feature: Try the active voice in the Playground

  Scenario: Generate playable speech with the active reference
    Given the operator uploaded the second reference recording
    When the operator opens the landing page
    Then the Playground shows a text box, a Generate audio button, and an audio player
    When the Playground submits the transcript "  Hello from the Playground.  "
    Then the Playground receives playable PCM WAV audio
    And the renderer received the transcript "Hello from the Playground." and the second recording

  Scenario: Ask for a reference recording when none is active
    When the Playground submits the transcript "Hello from the Playground."
    Then the HTTP response status is 503
    And the Playground error mentions "Upload a reference recording"
    And the renderer was never called

  Scenario Outline: Reject a transcript beyond the character limit
    Given the operator uploaded the first reference recording
    When the Playground submits a 5001-character transcript to <path>
    Then the HTTP response status is 422
    And the Playground error mentions "1–5,000 characters"
    And the renderer was never called

    Examples:
      | path         |
      | /speech      |
      | /speech/jobs |

  Scenario: Generate audio from a 5000-character transcript in the background
    Given the operator uploaded the first reference recording
    And the Playground renderer is paused
    When the browser starts a speech job with a 5000-character transcript
    Then the speech job is pending
    When the Playground renderer resumes
    Then the speech job returns playable PCM WAV audio
    And the renderer received the full transcript and the first recording

  Scenario: Report generation errors from a background job
    When the browser starts a speech job with a 25-character transcript
    Then the speech job ends with HTTP 503
    And the Playground error mentions "Upload a reference recording"
    And the renderer was never called
