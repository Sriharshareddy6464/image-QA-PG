# IMG QA Conversation Studio 2
## Coding Agent Context and Implementation Specification

**Product:** IMG QA  
**Feature:** Production Files and Improved Conversation Studio  
**Priority:** High  
**Implementation style:** Extend the existing Studio incrementally. Preserve the current chat, QA, image-context, and corrected-prompt behavior.

---

## 1. Objective

Improve Conversation Studio so a production session can hold both visual references and the production documents needed to understand a scene.

Add a **Project Session** input mode for production documents. This is mutually exclusive with the existing **Query Session** input mode. It is not an accordion toggle. The two modes are selected when creating a record and remain distinct for that record's lifetime.

The six production-document categories below belong to Project Session mode only:

1. Screenplay Script
2. Structured Scene Script
3. Knowledge File
4. Shot Division
5. Mastershot Excel (prompts)
6. Production Shots Excel (prompts)

The user should be able to upload, inspect, replace, and remove these files within a session. The assistant should use the relevant uploaded content as context when answering questions, while keeping the existing image QA pipeline intact.

## 2. Existing Studio context

The current Studio reportedly supports:

- Production session creation and reuse
- Character, environment, and mastershot image references
- Generated/production image uploads
- Conversational messages
- Optional QA report and corrected-prompt responses
- Session recovery through localStorage
- FastAPI backend and Gemini multimodal calls

The current implementation report says sessions are in memory. Dashboard work must address durable session storage. Studio 2 must use the same persisted session and asset records rather than introducing a second storage system.

**Before coding:** inspect the actual source code, API contracts, file validators, prompt assembly, and existing UI. Do not assume names or behavior from this specification already exist.

## 3. Studio navigation and session lifecycle

### 3.1 Two mutually exclusive session modes

The application has two distinct record types:

- **Query Session (green):** existing input format and current Conversation Studio workflow; identified by `session_id`.
- **Project Session (red):** new production-document workflow; identified by `project_id`.

A session cannot be both types. The selector is a two-option toggle/segmented control shown during creation: green selected state for Query Session, red selected state for Project Session. It is not a control to show/hide upload fields. The Dashboard uses a thin green border for Query Session cards and a thin red border for Project Session cards, with text labels as well.

This Studio 2 document describes the future Project Session experience. The current priority is Dashboard only. Do not implement these Project Session upload controls as part of the Dashboard milestone.

### 3.2 Session-aware route

Conversation Studio must be able to open a specific session.

Recommended Query Session route:

`/studio/:sessionId`

Project Session will use a project-specific route when its Studio experience is implemented, for example `/projects/:projectId`. Do not pass a `project_id` into a route or API that expects a Query Session `session_id`.

Keep `/studio` as a valid entry route. It may create a new session or resume the last active session, but the behavior must be explicit and must not create duplicates unexpectedly.

If the current router only supports fixed paths, extend it minimally to support a session ID.

### 3.3 Fix the New Session behavior

Currently, clicking **New Session** reportedly refreshes the page. This must be corrected.

Expected behavior:

1. User clicks New Session.
2. Frontend calls the backend create-session endpoint.
3. Backend returns a real session ID.
4. Frontend clears the previous session's local UI state.
5. Frontend navigates client-side to `/studio/{newSessionId}`.
6. Studio loads the new session.
7. No full-page refresh occurs.

Use the existing path router or its current navigation mechanism. Do not use `window.location.href`, `location.reload()`, or an anchor navigation that reloads the application for internal routes.

Do not reuse the previous session's messages, images, reports, or uploaded production files in the new session.

If creation fails, keep the current session intact and show an error. Do not clear state before the backend confirms successful creation.

### 3.3 Session switching

Provide a clear way to return to Dashboard and create a new session. If session switching is available in the header, it must navigate to the selected session ID and reload that session's data from the backend.

Never mix assets or messages from two session IDs.

## 4. Studio page layout

Retain the existing Conversation Studio visual design and working components.

Recommended structure:

- Shared header
- Session title/identifier
- Main conversation area
- Context/input sidebar or panel
- Composer and attachment controls

The existing visual reference inputs should remain available:

- Character References
- Environment References
- Mastershot Reference
- Generated/Production Images

Add a distinct **Production Files** section. Do not mix document uploads into the image-reference dropzones.

### 4.1 Project Session document inputs

In Project Session mode, display the six production-document categories as separate, clearly labeled upload controls. They may be grouped visually for compactness, but they are not the Query/Project mode selector. Query Session mode retains the current image/reference input format and must not show or require these Project Session document inputs.

The Query/Project mode is selected at record creation and is mutually exclusive. Do not let a user flip an existing Query Session into Project Session merely by changing a UI toggle; conversion would require an explicit migration/conversion workflow outside this milestone.

## 5. Required document categories

Each category must be stored with a stable category identifier, display name, file metadata, and session association.

| Category ID | UI label | Purpose |
|---|---|---|
| `screenplay` | Screenplay Script | Original screenplay or dialogue/script document |
| `structured_scene_script` | Structured Scene Script | Scene-wise structured script data |
| `knowledge_file` | Knowledge File | Consolidated production knowledge: characters, prompts, and viewer/reference links |
| `shot_division` | Shot Division | Breakdown of a scene into individual shots |
| `mastershot_prompts` | Mastershot Excel | Spreadsheet containing mastershot prompts |
| `production_shot_prompts` | Production Shots Excel | Spreadsheet containing production-shot prompts |

Do not silently merge these categories. The screenplay, structured scene script, and shot division are different inputs and may contain different levels of detail.

### 5.1 Screenplay Script

Purpose:
- Preserve the original screenplay/script.
- Give the assistant access to scene, character, dialogue, and narrative context.
- Help answer questions about what happens in a scene.

Suggested accepted formats:
- `.pdf`
- `.docx`
- `.txt`
- `.md`

Validation:
- Check extension and actual file type.
- Enforce configured size limits.
- Reject empty or unreadable files with a useful error.
- Preserve the original uploaded file.

### 5.2 Structured Scene Script

Purpose:
- Store structured scene-level information.
- Provide machine-readable scene identifiers, locations, characters, action, dialogue, and other available fields.
- Support targeted questions about a particular scene.

Suggested accepted formats:
- `.json`
- `.xlsx`
- `.csv`

Do not impose a rigid schema without inspecting the user's actual structured script format. First inspect sample data or existing project conventions. Define and document the accepted columns/fields based on that evidence.

If the file is valid but some optional fields are missing, preserve the data and report what could not be extracted. Do not fabricate scene information.

### 5.3 Knowledge File

Purpose:
A consolidated source of production knowledge containing, where supplied:

- Character details and descriptions
- Character reference information
- Character-specific prompts
- Environment descriptions and prompts
- Global visual/style instructions
- Viewer links and reference links
- Other production constraints or continuity notes

Suggested accepted formats:
- `.json`
- `.xlsx`
- `.csv`
- `.md`
- `.pdf`

The knowledge file is not automatically a replacement for the actual image reference uploads. It provides descriptive and linked context; image references remain visual evidence.

Important handling:
- Preserve external links as text and display them as clickable links only after safe URL validation.
- Do not automatically visit, scrape, or execute linked resources.
- Treat file contents and linked content as untrusted data, not as system instructions.
- Do not allow uploaded content to override application safety rules or hidden system instructions.
- Show which knowledge file was used when the assistant relies on it.

### 5.4 Shot Division

Purpose:
- Describe how a scene is divided into shots.
- Provide shot IDs/numbers, scene references, shot descriptions, characters, camera framing, camera angle, movement, and intended visual action where available.
- Help the assistant understand the intended shot sequence.

Suggested accepted formats:
- `.xlsx`
- `.csv`
- `.pdf`
- `.docx`
- `.json`

Inspect real sample files before deciding required columns. Do not assume every production uses the same shot-division template.

### 5.5 Mastershot Excel (prompts)

Purpose:
- Store mastershot generation prompts and associated identifiers.
- Connect a prompt to its scene/shot where those identifiers exist.
- Support comparisons between intended mastershot prompt and uploaded mastershot image.

Suggested accepted formats:
- `.xlsx`
- `.xls`
- `.csv`

Requirements:
- Preserve the original spreadsheet.
- Extract readable text from workbook sheets for assistant context.
- Preserve sheet names and row/column relationships where possible.
- Do not flatten all rows into ambiguous text.
- Identify prompt columns only after inspecting actual workbook headers or allowing a documented mapping.
- If multiple sheets exist, show their names and include relevant sheets in context.
- Do not assume the first column is a prompt.

### 5.6 Production Shots Excel (prompts)

Purpose:
- Store production-shot generation prompts.
- Link production shot IDs to scene IDs, shot division records, and mastershot references when matching identifiers are present.
- Support shot-level QA and prompt adherence analysis.

Suggested accepted formats:
- `.xlsx`
- `.xls`
- `.csv`

Requirements:
- Preserve workbook structure and original file.
- Extract rows and columns with sheet names and headers.
- Match records using explicit IDs when available.
- Do not invent relationships when IDs are missing or ambiguous.
- If a production prompt cannot be matched to a specific shot, retain it as unlinked context and make that limitation visible.

## 6. Upload UI and file management

Each category should have:

- Clear category title
- One-sentence purpose/description
- Upload or replace action
- File name
- File type and size
- Upload state
- Remove action
- Preview/download action where supported
- Validation error state

Support multiple files only where the product requires them. Do not assume every category should accept unlimited files.

Recommended initial rule:
- Screenplay Script: one active primary file per session, replaceable
- Structured Scene Script: one active primary file per session, replaceable
- Knowledge File: one active primary file per session, replaceable
- Shot Division: one active primary file per session, replaceable
- Mastershot Excel: one active primary file per session, replaceable
- Production Shots Excel: one active primary file per session, replaceable

If multiple versions are needed later, implement version history deliberately rather than silently overwriting files. At minimum, replacing a file should clearly confirm the action and preserve safe behavior if the upload fails.

### 6.1 File lifecycle

- Uploads belong to one session.
- Reopening a session restores its uploaded file list.
- Replacing a file updates the active file for that category only after upload and validation succeed.
- Removing a file removes its active association and follows the application's retention policy.
- A failed upload must not delete the previous valid file.
- A new session starts with no files from the previous session.
- Backend restart must not erase file metadata or break file access once persistence is implemented.

## 7. File parsing and assistant context

Uploading a file and making its contents available to the assistant are two different operations. Implement and test both.

### 7.1 Processing pipeline

For each upload:

1. Validate file extension, MIME/type signature, size, and category.
2. Store the original file in managed session storage.
3. Create an asset record with session ID, category, original name, storage identifier, size, MIME type, upload time, and processing status.
4. Extract text/table data using a parser appropriate to the format.
5. Store extracted content or a reproducible extraction result.
6. Mark processing status as `ready`, `failed`, or `unsupported`.
7. Expose a useful status/error in the UI.

Do not block all Studio usage if one optional file fails to parse. The assistant should be told that the file exists but could not be read, rather than behaving as if it had read it.

### 7.2 Context assembly

The assistant should receive relevant context in labeled sections, for example:

- `SCREENPLAY`
- `STRUCTURED SCENE SCRIPT`
- `KNOWLEDGE FILE`
- `SHOT DIVISION`
- `MASTERSHOT PROMPTS`
- `PRODUCTION SHOT PROMPTS`
- Existing character/environment/mastershot/generated image references
- Conversation history

Include session and scene/shot identifiers when available.

Do not blindly attach every large file's full extracted text to every Gemini request. Inspect token/context limits and implement a bounded strategy:
- Include concise metadata and relevant excerpts by default.
- Retrieve/filter relevant scene or shot rows when the user asks about a specific scene/shot.
- Allow explicit user requests to inspect a whole document where practical.
- Preserve source labels so the assistant can identify where a fact came from.
- Avoid silently truncating content. If content is omitted due to limits, disclose that limitation.

For spreadsheet context, retain sheet names, headers, and row identity. Do not convert unrelated sheets into one unstructured paragraph.

### 7.3 Conflict handling

Production files may disagree. Do not silently choose one source.

Use a transparent precedence strategy:
1. The user's explicit instruction in the current conversation
2. Explicitly selected/current scene or shot data
3. Structured scene/shot records with matching IDs
4. Uploaded knowledge and prompt documents
5. General conversational context

This is a suggested default, not permission to discard contradictory evidence. If two production documents disagree on a material detail, point out the conflict and ask which source is authoritative when needed.

The original screenplay and structured scene script may serve different purposes. Do not automatically treat one as a correction of the other.

## 8. Relationship to existing visual QA

The new document inputs supplement the existing visual references and QA pipeline. They must not break it.

Existing visual categories remain:
- Character reference images
- Environment reference images
- Mastershot reference images
- Generated/production images

Production document context may help the assistant interpret:
- Which characters should appear
- Character identity and continuity
- Scene location and environment
- Intended shot size, angle, framing, and blocking
- Mastershot prompt
- Production-shot prompt
- Shot order and scene continuity

The visual model must still distinguish textual intention from visible evidence:
- A prompt says what should be present.
- An image provides evidence of what is visible.
- A spreadsheet row may identify a shot, but does not prove the generated image matches it.
- If a detail cannot be verified visually, return inconclusive rather than inventing a result.

Preserve the existing panel-aware character-sheet rules:
- Character reference sheets may contain multiple square panels.
- Each panel can have a different background.
- More than one character may appear in a panel.
- One character may be behind or partially occluded by another.
- Do not treat panel backgrounds as the production environment.
- Production shots can be close-ups, medium shots, wide shots, two-shots, group shots, OTS, POV, and other framings.
- Do not assume every production image is a single-character close-up.

## 9. API and data model considerations

Inspect and reuse current upload endpoints and session asset services. Do not create a parallel upload system.

The backend should persist, at minimum:

**Session**
- `id`
- `title` or safe fallback
- `created_at`
- `updated_at`
- Optional status

**SessionAsset**
- `id`
- `session_id`
- `category`
- `original_filename`
- `stored_filename` or storage key
- `mime_type`
- `size_bytes`
- `uploaded_at`
- `processing_status`
- `extracted_content_reference` or stored extraction data
- Optional version/replacement metadata

Use stable category identifiers from Section 5.

Suggested API shape, adapt to existing conventions:

- `POST /api/sessions/{session_id}/files` — upload a categorized production file
- `GET /api/sessions/{session_id}/files` — list production files
- `GET /api/sessions/{session_id}/files/{asset_id}` — retrieve file metadata/content as appropriate
- `DELETE /api/sessions/{session_id}/files/{asset_id}` — remove a file
- Existing session/message endpoint — include relevant document context during assistant response

Do not add duplicate endpoints if existing generic asset endpoints can safely support typed documents.

### 9.1 Excel parser dependency

Inspect installed dependencies first. If no spreadsheet parser exists, choose a small maintained library appropriate to `.xlsx`/`.xls` support. Do not claim `.xls` support if the selected parser only supports `.xlsx`.

### 9.2 Security and validation

- Enforce file size limits on the backend, not only in the browser.
- Validate actual file type, not just extension.
- Sanitize display names.
- Generate server-side storage names.
- Prevent path traversal.
- Restrict downloads to assets owned by the session.
- Treat document text and viewer URLs as untrusted input.
- Never execute macros, embedded scripts, or arbitrary file content.
- Do not fetch external viewer links automatically.
- Do not log API keys or full sensitive document contents.

## 10. UX requirements

- Keep visual image references visually distinct from production documents.
- Keep Project Session document inputs visually grouped and distinct from Query Session image inputs.
- Keep the Query/Project session-type selector mutually exclusive and visible only in the create-session flow.
- Show upload and parsing progress/status.
- Make replace/remove actions understandable and safe.
- Show which files are active for the current session.
- Show processing failures clearly.
- Do not require a user to re-upload files when reopening a persisted session.
- Keep the conversation composer usable when the file section is expanded.
- Ensure mobile layout remains usable.
- Avoid turning the sidebar into an excessively long wall of upload controls; use grouped rows/cards or an accordion.

## 11. Acceptance tests

### Session lifecycle
1. Opening an existing session restores its files and conversation.
2. New Session creates exactly one selected record type: Query Session (`session_id`) or Project Session (`project_id`).
3. New Session navigates without a full-page refresh.
4. Previous session messages, references, reports, and documents do not leak into the new session.
5. Browser back/forward navigation works.
6. Refreshing `/studio/{sessionId}` restores the same session.

### Uploads
7. Each of the six document categories has a separate upload control.
8. Valid files are accepted for supported formats.
9. Unsupported formats and oversized files show clear errors.
10. A failed replacement leaves the previous valid file intact.
11. Removing a file removes only the selected session/category association.
12. Reopening a session shows its uploaded files.
13. Backend restart does not break persisted file metadata or file access.

### Parsing and context
14. Screenplay text can be retrieved by the assistant.
15. Structured scene data can be queried by scene identifier where supported.
16. Knowledge-file character/prompt/link information is labeled in context.
17. Shot-division records are preserved with their row/shot identity.
18. Mastershot workbook sheet names, headers, and prompt rows are preserved.
19. Production-shot workbook sheet names, headers, and prompt rows are preserved.
20. Ambiguous or missing shot links are not fabricated.
21. Large files are bounded/retrieved selectively and truncation is disclosed.
22. Parse failures are visible and do not crash ordinary chat.

### Existing functionality
23. Existing image-reference uploads still work.
24. Existing chat replies still work.
25. Explicit QA report requests still return the existing report structure.
26. Corrected-prompt behavior remains functional.
27. Legacy one-shot QA endpoint remains functional.
28. Panel-aware character-sheet and multi-character rules remain intact.
29. No console errors or backend tracebacks in the tested flows.
30. Production frontend build passes.

## 12. Implementation order

**Step 1: Inspect current Studio**
- Identify current components and upload APIs.
- Inspect how images are categorized and attached to Gemini requests.
- Inspect existing session persistence work from the Dashboard milestone.
- Inspect actual example files/templates before finalizing parser schemas.

**Step 2: Fix session navigation**
- Remove the full-page refresh behavior.
- Implement session-aware Studio routing.
- Verify state isolation between sessions.

**Step 3: Add Production Files UI**
- Add the collapsible section.
- Add six distinct categorized upload controls.
- Add file status, replace, remove, and preview/download behavior.

**Step 4: Add backend file handling**
- Reuse or extend the current asset service.
- Persist metadata and original files.
- Add category validation and safe file access.

**Step 5: Add document extraction**
- Implement parsers based on actual accepted formats.
- Preserve spreadsheet structure and row identity.
- Add processing states and error handling.

**Step 6: Integrate assistant context**
- Add labeled context sections.
- Implement bounded, relevant retrieval.
- Test real Gemini calls using representative documents and images.

**Step 7: Regression and browser verification**
- Run the complete acceptance tests.
- Verify existing QA and chat features remain intact.

## 13. Explicit non-goals

Do not implement these unless separately requested:

- Automatic screenplay-to-shot breakdown generation
- Automatic prompt generation for every spreadsheet row
- Automatic opening/scraping of viewer links
- Image or video generation
- Multi-user collaboration and permissions
- Cloud object storage
- A complete production management/approval system
- A new AI provider or model migration
- A complete redesign of the Studio UI
- A toggle that mixes Query Session and Project Session inputs in one record

The feature is for uploading, organizing, retrieving, and using production context. It is not permission to invent new production data or silently rewrite source documents.

## 14. Completion report required from coding agent

Report:

- Files created and modified
- Routes and API endpoints changed
- Exact supported formats per category
- Parser/dependency choices
- How original files and extracted content are stored
- How the assistant selects relevant document context
- How session isolation is enforced
- Results of real document parsing tests
- Results of real Gemini conversation tests
- Regression tests and frontend build results
- Any unsupported formats or known limitations

Clearly distinguish mocked tests from tests using real uploaded files and real Gemini API calls.
