# IMG QA Dashboard
## Coding Agent Context and Implementation Specification

**Product:** IMG QA  
**Feature:** Production Session Dashboard  
**Priority:** High  
**Implementation style:** Incremental changes to the existing MVP 2 application. Preserve working Conversation Studio behavior.

---

## 1. Objective

Add a page named **Dashboard** where users can find and reopen their production sessions.

Each session must be represented by a card. Selecting a card opens a session detail view showing:

- Session information and status
- All inputs and uploaded reference files
- Conversation history
- QA reports
- Corrected prompts
- Generated/production images associated with the session

The Dashboard must make it possible to continue work without relying on browser refresh, manually remembering session IDs, or losing track of earlier sessions.

## 2. Existing application context

The application currently has:

- `/` — Production Workflow landing page
- `/studio` — Conversation Studio
- A lightweight path-based router, reportedly implemented without a routing library
- FastAPI backend
- Session/message/image APIs
- In-memory session metadata and session assets under `backend/.data/sessions/`
- Frontend localStorage-based session recovery

The current implementation report says session metadata is held in memory. Files on disk alone do not make sessions persistent if the backend cannot reconstruct their metadata and relationships after restart.

**Before coding:** inspect the current repository and verify the actual router, API routes, session model, storage implementation, and current branch. Treat this document as the target specification, not proof that every reported implementation detail still matches the code.

## 3. Navigation and routes

Add Dashboard without removing or changing the purpose of existing pages.

| Route | Page | Purpose |
|---|---|---|
| `/` | Workflow | Production instructions and resource links |
| `/dashboard` | Dashboard | Browse and manage production sessions |
| `/dashboard/:sessionId` | Session Details | Review one session's inputs, chat, and reports |
| `/studio` | Conversation Studio | Start or continue a production conversation |

If the existing path router does not support dynamic route parameters, extend it minimally. Do not add a routing dependency unless the current router cannot safely support the required routes.

### Shared navigation

The shared header should provide navigation to:

- Workflow
- Dashboard
- Conversation Studio

Show the active page clearly. Do not create duplicate headers on the new pages.

## 4. Dashboard page

### 4.1 Page structure

Recommended layout:

1. Shared header
2. Page title: **Production Dashboard**
3. Short description: “Your production sessions, references, conversations, and QA history.”
4. Primary action: **New Session**
5. Search and filter controls
6. Session card grid
7. Empty, loading, and error states

Keep the existing visual language and responsive behavior. Do not redesign the whole application.

### 4.2 New Session action

Clicking **New Session** must:

1. Create a new session through the backend.
2. Receive the new session ID.
3. Navigate to Conversation Studio for that session.
4. Initialize the studio state for that session.

Do not use `window.location`, `location.href`, or a full-page refresh for normal in-app navigation. Use the existing client-side router.

If session creation fails, show an actionable error and remain on the current page. Do not navigate to a fake or locally generated session.

### 4.3 Session cards

Each card should show available, real session metadata:

- Session title or generated fallback title
- Created date/time
- Last updated date/time
- Status: In Progress, Completed, or Archived, if those states are implemented
- Number of uploaded assets
- Number of conversation messages
- Number of QA reports
- Optional latest activity preview

Do not invent metadata or display placeholder counts as if they were real.

A session title can initially be generated from the first meaningful user message, with a safe fallback such as `Untitled Session`. If title generation is not currently supported, use the fallback and leave title editing for a later enhancement.

### 4.4 Card interaction

Clicking a session card opens:

`/dashboard/:sessionId`

The detail page must load the selected session from the backend using its ID. It must not depend on the card's in-memory frontend state being present.

Provide a separate **Continue in Studio** action that opens the same session in Conversation Studio.

Do not make the entire card behave like a button if it contains nested interactive controls. Use accessible semantics and keyboard interaction.

### 4.5 Search and filters

Implement only filters supported by real session metadata:

- Search by session title
- Optional search by first/latest user message if available
- Sort by Last Updated (default, newest first)
- Sort by Created Date
- Optional status filter, only if statuses exist in the backend model

Search should be client-side for a small session list. If the list may become large, support backend pagination/search rather than loading every session indefinitely.

### 4.6 Empty, loading, and error states

**Empty state**
- Explain that no sessions exist yet.
- Show a clear **Create First Session** action.

**Loading state**
- Show a restrained skeleton or loading indicator.
- Avoid flashing an empty-state message before the request completes.

**Error state**
- Explain that sessions could not be loaded.
- Provide a Retry action.
- Do not silently show an empty dashboard when the API has failed.

## 5. Session Details page

The session detail page is opened by selecting a dashboard card.

### 5.1 Header

Show:

- Back to Dashboard
- Session title
- Created and last-updated timestamps
- Continue in Studio action

### 5.2 Detail sections

Use tabs or clearly separated sections:

**A. Overview**
- Session metadata
- Asset/message/report counts
- Latest activity

**B. Inputs and References**
- Original prompt, if supplied
- Character reference images
- Environment reference images
- Mastershot references
- Generated/production images
- Screenplay and production documents added through Studio 2
- File name, category, upload time, and preview/download action where supported

**C. Conversation**
- Chronological user and assistant messages
- Preserve message roles and timestamps
- Display image/file attachments in the correct message context
- Render structured QA reports and corrected prompts in the conversation where they originally occurred
- Do not flatten the conversation into an unordered text dump

**D. QA Reports**
- List all reports in chronological order
- Show report status and score only when actually returned by the backend
- Allow a report to be opened and read in full
- Preserve category, finding, severity, evidence, and recommendation fields from the existing schema
- Link a report to its source production image/message where that relationship is available

### 5.3 Read-only versus editing

The Dashboard detail view is primarily for review. Editing a conversation, changing references, or sending a new message should happen in Conversation Studio.

Do not duplicate the entire Studio composer inside the Dashboard.

## 6. Backend requirements

Inspect existing endpoints before adding new ones. Reuse current session, history, and asset services wherever possible.

The backend must support the following capabilities. Exact route names may be adapted to match the existing API conventions.

| Capability | Suggested endpoint | Expected result |
|---|---|---|
| List sessions | `GET /api/sessions` | Paginated session summaries |
| Get session detail | `GET /api/sessions/{session_id}` | Metadata and available counts |
| Get session history | Existing history endpoint or `GET /api/sessions/{session_id}/history` | Ordered messages |
| List session assets | Existing asset endpoint or `GET /api/sessions/{session_id}/assets` | Asset metadata |
| Get reports | Existing report/history data or `GET /api/sessions/{session_id}/reports` | Ordered QA reports |
| Create session | Existing `POST /api/sessions` | Newly created session |
| Delete session | Existing delete endpoint or a new one | Explicitly confirmed deletion |

Do not create duplicate endpoints if equivalent endpoints already exist.

### 6.1 Persistence is a requirement, not an optional polish item

The dashboard's core promise is to revisit previous work. Therefore, session records and their relationships must survive a backend restart.

Before implementing persistence:

1. Inspect whether a database or persistence layer already exists.
2. Reuse it if appropriate.
3. If no database exists, propose the smallest reliable local persistence solution. SQLite is a reasonable MVP option, but do not introduce a large database stack without need.
4. Persist session metadata, messages, asset metadata, and QA report data.
5. Keep uploaded files in managed storage and persist their paths/identifiers and metadata.
6. Ensure the backend can rebuild a session after restart.
7. Add migrations or a versioned schema strategy if a database is introduced.

Do not store binary image/file contents directly in ordinary session JSON records. Store files separately and persist stable asset identifiers and metadata.

### 6.2 Data integrity and safety

- Validate session IDs and return 404 for unknown sessions.
- Prevent one session from returning another session's assets or history.
- Use server-generated asset IDs and safe file names.
- Do not trust a client-provided filesystem path.
- Validate file access against the owning session.
- Do not delete files belonging to another session.
- Return consistent API error responses.

## 7. Frontend state and navigation

The Dashboard and Studio must use the same session identity and backend data.

- Store the active session ID in the route.
- Do not treat localStorage as the authoritative source of session history.
- localStorage may remember the last opened session or non-sensitive UI preferences.
- On opening a session route, fetch its data from the backend.
- Handle stale/deleted session IDs with a useful message and a link back to Dashboard.
- Avoid a full browser refresh when navigating between Workflow, Dashboard, Session Details, and Studio.
- Preserve browser back/forward navigation.

## 8. Acceptance tests

The coding agent must test these behaviors against the actual application.

1. Dashboard loads at `/dashboard`.
2. Existing Workflow route `/` still works.
3. Existing Studio route `/studio` still works.
4. Shared navigation works in both directions without full-page reload.
5. New Session creates a real backend session and opens it in Studio.
6. Creating a new session does not refresh the browser.
7. A session appears on Dashboard after creation.
8. A session card opens the correct detail page.
9. Inputs/references are displayed with correct labels and previews.
10. Conversation messages appear in chronological order.
11. QA reports and corrected prompts are accessible.
12. Continue in Studio opens the same session ID.
13. Browser refresh on a detail URL loads the same session.
14. Backend restart does not erase saved sessions, messages, metadata, or asset associations.
15. Unknown/deleted session IDs show a useful not-found state.
16. Empty, loading, and API-error states work.
17. Search and sorting work against real metadata.
18. Mobile layout is usable.
19. No console errors or broken links.
20. Existing one-shot QA endpoint and existing Studio workflows remain functional.

## 9. Implementation boundaries

- Do not rewrite Conversation Studio as part of this task.
- Do not change Gemini prompts or model behavior unless required by a verified integration issue.
- Do not add analytics, team collaboration, user roles, or cloud storage in this milestone.
- Do not add fake session data to make the Dashboard look populated.
- Do not claim persistence is complete unless a backend restart test passes.
- Keep the change incremental and reviewable.

## 10. Suggested implementation order

**Step 1: Repository inspection**
- Confirm current routes and session APIs.
- Confirm whether sessions are in-memory and whether any database exists.
- Identify how messages, reports, and assets are stored.

**Step 2: Persistence**
- Implement the smallest durable storage layer required.
- Add restart/reload tests before building the Dashboard UI.

**Step 3: Session listing and detail APIs**
- Add or adapt list/detail endpoints.
- Verify returned data and access isolation.

**Step 4: Dashboard UI**
- Build session cards, search/sort, empty/loading/error states.
- Add the session detail page.

**Step 5: Studio integration**
- Fix new-session navigation so it does not trigger a full-page refresh.
- Ensure Dashboard and Studio open the same session record.

**Step 6: Verification**
- Run backend tests, frontend build, and browser tests.
- Test backend restart persistence.
- Report exact tests run and any limitations.

## 11. Completion report required from coding agent

At completion, report:

- Files created and modified
- Routes added
- API endpoints added or reused
- Persistence mechanism and schema
- How asset files are stored
- Tests run and results
- Explicit confirmation of backend-restart persistence
- Any known limitations

Do not report a test as passed unless it was actually executed.
