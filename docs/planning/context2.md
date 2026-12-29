# IMG QA -- CONTEXT 2

## Conversational Production Assistant

**Document purpose:** This document defines the next product direction
for IMG QA, evolving it from a one-shot image QA tool into a continuous,
multimodal conversational assistant for AI filmmaking production.

------------------------------------------------------------------------

## 1. Product Direction

IMG QA is evolving from a single-submit image checker into a
**Conversational AI Production Assistant**.

The user should be able to upload production references and generated
images, then continuously ask questions about character consistency,
environment continuity, composition, shot types, visual deviations, and
prompt corrections.

The assistant must retain the context of the active production session
so users do not need to re-upload the same references for every
follow-up question.

**Core identity:** IMG QA is a visual production supervisor and query
assistant, not an image generator or image editor.

## 2. Core User Workflow

1.  Create a production session.
2.  Upload the required production context:
    -   Character reference sheet(s)
    -   Environment reference sheet(s)
    -   Mastershot reference(s)
    -   Original generation prompt
    -   Generated production image(s)
3.  Start a natural-language conversation.
4.  Ask follow-up questions using the existing session context.
5.  Upload additional images or revised generations when needed.
6.  Request a full QA report, comparison, or corrected generation
    prompt.

The assistant should understand whether a newly uploaded image is: - A
replacement for an existing reference - A new generated version - An
additional reference - A separate production shot

If intent is ambiguous, ask one concise clarification.

## 3. Production Context and Visual Understanding

### 3.1 Character Reference Sheets

A character reference sheet may contain multiple independent square or
rectangular panels.

Rules: - Detect and reason about individual panels where possible. -
Associate each character's identity, appearance, clothing, and visual
traits with the correct panel. - Do not interpret the entire character
sheet as one continuous environment. - Each panel may have a different
background. - A panel may contain more than one visible character. - One
character may appear behind or partially overlap another character. - Do
not treat incidental characters in a panel as errors by default. - If
panel boundaries or character associations are unclear, report
uncertainty instead of inventing details.

### 3.2 Environment References

Environment references define the scene location, layout, architecture,
furniture, props, lighting, and environmental continuity.

Rules: - Treat environment references as the source of environmental
requirements. - Do not use backgrounds inside character-sheet panels as
the production environment unless explicitly instructed. - Distinguish
required environmental elements from incidental details. - Do not mark
an object missing when it may simply be outside the camera frame or
occluded.

### 3.3 Mastershot References

The mastershot defines the intended visual composition of the production
image.

It may specify: - Shot size and framing - Camera angle and perspective -
Character count and placement - Relative positioning and depth -
Foreground, middle-ground, and background relationships - Character
visibility and interaction - Scene composition

Do not assume a production shot is always a close-up or contains only
one character.

Supported shot types may include: - Extreme close-up - Close-up - Medium
close-up - Medium shot - Medium wide shot - Wide shot - Extreme wide
shot - Two-shot - Group shot - Over-the-shoulder - Point-of-view - Other
compositions supported by the reference

The intended composition must be inferred from the mastershot and
original prompt, not from a fixed assumption.

### 3.4 Multiple Characters and Spatial Relationships

The assistant must support scenes containing multiple characters.

It should understand relationships such as: - One character standing
behind another - One character partially visible - Characters sitting or
standing beside each other - Foreground and background character
placement - Characters facing, looking at, or interacting with one
another - Intentional overlap or occlusion

Additional characters must not automatically be classified as unwanted.
Flag them only when they contradict the intended scene, mastershot, or
explicit prompt.

## 4. Assistant Capabilities

The assistant should support natural-language queries such as:

  -----------------------------------------------------------------------
  User query                          Expected capability
  ----------------------------------- -----------------------------------
  Is the character correct?           Character consistency analysis

  Why does the background differ?     Environment comparison

  Can two characters appear in one    Multi-character composition
  frame?                              reasoning

  Is this a close-up or medium shot?  Shot classification

  Is Arun supposed to be behind       Spatial relationship validation
  Sania?                              

  What are the deviations?            Production QA

  Fix my original prompt              Corrective prompt generation

  Compare this new image              Re-evaluate a new generation

  What changed from the previous      Version comparison, when both
  image?                              images are available

  Is the environment consistent?      Environment continuity analysis
  -----------------------------------------------------------------------

The assistant should answer the user's actual question first. It should
not generate a full QA report or rewrite the prompt for every
conversational message unless requested or clearly useful.

## 5. Core Behaviour Rules

1.  Retain uploaded references and relevant conversation context within
    the active session.
2.  Understand follow-up questions without requiring repeated uploads.
3.  Separate character identity, environment continuity, and shot
    composition.
4.  Understand multiple characters in one frame.
5.  Do not assume every production shot is a close-up.
6.  Do not assume only one character should be visible.
7.  Do not flag incidental or overlapping characters without checking
    scene intent.
8.  Do not treat character-sheet panel backgrounds as the production
    environment.
9.  Never invent visual evidence or claim certainty when evidence is
    insufficient.
10. Use `inconclusive` when an element cannot be verified because it may
    be occluded, outside the frame, or unclear.
11. Preserve correct elements when generating a corrected prompt.
12. Correct only identified deviations and maintain the original scene
    intent and style.
13. Keep context isolated between production sessions.
14. If the user uploads a new image, determine its role before replacing
    existing context.
15. Do not generate or edit images in this MVP.

## 6. Existing Technical Baseline

The existing project is implemented with:

-   Frontend: React + Vite
-   Styling: Tailwind CSS
-   Backend: Python + FastAPI
-   AI integration: Gemini multimodal API
-   Validation: Pydantic
-   Storage: Local temporary storage
-   Database: No persistent database currently

Project location on the user's Windows machine:

`C:\Users\Sriharsha\Clients\fastpace\img-qa`

Existing backend pipeline: - `backend/app/services/vision.py` -
`backend/app/services/prompt_builder.py` -
`backend/app/prompts/qa_instructions.txt` -
`backend/app/schemas/qa_schema.py` - `backend/app/config.py`

Existing frontend components include: - `Studio.jsx` -
`ImageDropzone.jsx` - `QAReport.jsx` - `CorrectedPrompt.jsx` -
`qaApi.js`

The existing pipeline performs: 1. Requirements extraction from
character reference, environment reference, mastershot reference, and
original prompt. 2. Generated-image evaluation against extracted
requirements. 3. Pydantic validation of the QA report. 4. Corrected
prompt generation.

The existing report UI displays status, checks, severity, expected and
observed evidence, correction strategy, and a copy-ready corrected
prompt.

**Implementation constraint:** Reuse and extend the working project. Do
not rewrite the architecture or discard the existing QA pipeline without
a demonstrated need.

## 7. Proposed Conversational Architecture

``` text
React Chat Interface
    |
    v
FastAPI Conversation API
    |
    +-- Session Manager
    |
    +-- Message History
    |
    +-- Production Context Manager
    |      |
    |      +-- Character References
    |      +-- Environment References
    |      +-- Mastershot References
    |      +-- Original Prompt
    |      +-- Generated Images
    |
    +-- AI Provider Layer
    |      |
    |      +-- Gemini (current multimodal provider)
    |      +-- Groq (alternative provider, subject to model capability)
    |
    v
Production Intelligence
    |
    +-- Character Consistency
    +-- Environment Continuity
    +-- Composition Analysis
    +-- Visual QA
    +-- Image/Version Comparison
    +-- Corrected Prompt Generation
    |
    v
Structured Conversational Response
```

Provider selection and fallback must be implemented explicitly. Having
both API keys in `.env` does not automatically create provider
switching.

Gemini is the current working integration target. Groq should only be
used for tasks supported by the selected Groq model. Do not assume a
Groq text model can perform image understanding. Verify the selected
model's multimodal capabilities before routing image-analysis requests
to it.

## 8. Proposed API Endpoints

``` text
POST   /api/sessions
POST   /api/sessions/{session_id}/messages
POST   /api/sessions/{session_id}/images
GET    /api/sessions/{session_id}/history
DELETE /api/sessions/{session_id}
```

Responsibilities:

-   `POST /api/sessions`: Create a production session and return its ID.
-   `POST /api/sessions/{session_id}/messages`: Submit a user message
    and return the assistant response.
-   `POST /api/sessions/{session_id}/images`: Add or update image
    context in the session.
-   `GET /api/sessions/{session_id}/history`: Retrieve conversation
    history.
-   `DELETE /api/sessions/{session_id}`: Delete the session and its
    temporary data.

These are proposed endpoints, not claims that they are already
implemented. Confirm existing routes before adding or changing them.

## 9. Session and Context Management

For the first conversational MVP: - Use a unique session ID for each
production session. - Keep message history and reference metadata
associated with that session. - Store uploaded images using temporary
local storage and reference them by ID/path internally. - Do not
repeatedly send every historical image to the model when unnecessary. -
Include relevant conversation history and production context when
answering follow-up questions. - Define upload replacement rules so new
images do not silently overwrite unrelated references. - Keep sessions
isolated from one another.

In-memory session storage is acceptable for an initial local demo, but
it is temporary and will be lost when the backend restarts. Add SQLite
or another persistence layer only when session persistence is required.

## 10. Frontend Direction

Replace the one-shot Analyze workflow with a chat-based production
studio.

The interface should include:

### Production context area

-   Character reference uploads
-   Environment reference uploads
-   Mastershot uploads
-   Original generation prompt
-   Generated image/version attachments

### Conversation area

-   User and assistant messages
-   Image attachments and previews
-   Follow-up questions
-   Loading and error states
-   Context-aware assistant responses

### Rich response components

-   QA finding cards
-   Severity indicators
-   Expected versus observed evidence
-   Character/environment/composition summaries
-   Image comparison views where supported
-   Corrected prompt cards with copy action
-   Full QA report when requested

Keep existing upload, report, and corrected-prompt components where
practical. Adapt them for use inside the conversation instead of
rebuilding them unnecessarily.

## 11. Implementation Milestones

### Milestone 1: Chat Interface

-   Replace the one-shot Analyze interaction with a conversational
    interface.
-   Preserve existing image upload components.
-   Display user and assistant messages.
-   Support image attachments and loading/error states.
-   Reuse QA report and corrected prompt components.

### Milestone 2: Conversation Backend

-   Add production session creation.
-   Add message submission and history retrieval.
-   Associate images and references with session IDs.
-   Add basic session context management.
-   Keep the existing QA endpoint operational during transition.

### Milestone 3: Multimodal Conversation

-   Connect the conversation endpoint to Gemini.
-   Supply relevant references, images, original prompt, and
    conversation context.
-   Support image-based follow-up questions.
-   Validate structured outputs where a QA result is returned.
-   Handle missing keys, rate limits, timeouts, invalid responses, and
    provider errors.

### Milestone 4: Production Intelligence

-   Improve character-sheet panel understanding.
-   Support multiple characters and spatial relationships.
-   Separate character-sheet backgrounds from production environments.
-   Improve shot-type and composition reasoning.
-   Add QA findings and corrected prompt responses as reusable chat
    components.
-   Support comparisons between successive generated images.

### Milestone 5: Testing

-   Test follow-up questions without re-uploading references.
-   Test multiple characters in one panel and one production frame.
-   Test different backgrounds across character-sheet panels.
-   Test close-ups, medium shots, wide shots, two-shots, and group
    shots.
-   Test foreground/background positioning and intentional occlusion.
-   Test environment mismatches and prompt contradictions.
-   Test inconclusive findings when objects are hidden or outside the
    frame.
-   Test session isolation and provider failures.
-   Re-run the original 10 QA scenarios.

## 12. Original QA Test Scenarios to Preserve

  -----------------------------------------------------------------------
  ID                      Scenario                Expected result
  ----------------------- ----------------------- -----------------------
  01                      All references and      Pass
                          generated image match   

  02                      Wrong hairstyle         Character deviation

  03                      Wrong clothing          Character deviation

  04                      Required furniture      Environment deviation,
                          missing                 if verifiable

  05                      Wrong background        Environment deviation

  06                      Incorrect camera angle  Composition deviation

  07                      Wrong subject           Composition deviation
                          positioning             

  08                      Prompt says daytime,    Prompt adherence
                          output is nighttime     deviation

  09                      Extra unwanted          Flag only if it
                          character               contradicts intended
                                                  scene

  10                      Reference object hidden Inconclusive, not
                          outside frame           automatic failure
  -----------------------------------------------------------------------

Add new tests: - Character sheet contains multiple independent panels
with different backgrounds. - Two characters appear in one reference
panel. - One character is intentionally behind another. - Production
shot contains multiple characters. - Production shot is a wide or group
shot rather than a close-up. - New generated image is compared with a
previous version in the same session.

## 13. Engineering Constraints and Priorities

-   Preserve the working React + Vite and FastAPI application.
-   Prefer small, incremental changes over architectural rewrites.
-   Keep the existing QA pipeline usable while introducing chat.
-   Do not add microservices, queues, Redis, or a database without a
    concrete requirement.
-   Do not assume Groq supports image input; verify model capabilities.
-   Keep API keys exclusively in backend environment variables.
-   Never expose API keys to the frontend or logs.
-   Validate all model-generated structured output with Pydantic.
-   Keep errors understandable and actionable.
-   Do not claim that a feature is implemented until it has been tested.
-   Test actual model behaviour with real API calls; mock tests only
    verify integration paths and contracts.

## 14. Immediate Next Actions

1.  Inspect the current project files and actual endpoint/component
    implementations.
2.  Preserve the working Gemini extraction and evaluation pipeline.
3.  Design the session data model and conversation request/response
    contract.
4.  Implement the React chat interface using existing components.
5.  Implement session and message endpoints in FastAPI.
6.  Connect one conversational request to Gemini with relevant session
    context.
7.  Verify follow-up questions and image uploads end-to-end.
8.  Improve visual reasoning instructions for multi-panel character
    sheets and multi-character production shots.
9.  Add provider fallback only after verifying the selected alternative
    model's capabilities.

**Development principle:** Build a reliable conversational layer around
the existing IMG QA engine. Do not replace a working pipeline merely to
make the product look like a chat application.
