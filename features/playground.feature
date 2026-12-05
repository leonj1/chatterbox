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
    And the Playground error mentions "Upload a reference WAV"
    And the renderer was never called

  Scenario: Reject a transcript beyond the character limit
    Given the operator uploaded the first reference recording
    When the Playground submits a 301-character transcript
    Then the HTTP response status is 422
    And the Playground error mentions "1–300 characters"
    And the renderer was never called
