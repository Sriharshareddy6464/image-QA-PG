# IMG QA

Conversational AI production supervisor for generated filmmaking frames.

The app opens on a **Production Workflow** launchpad with the team's manual, Gems, n8n
forms, datasets and sheet templates. From there, open the **Production Dashboard** to
revisit any saved session, or go straight to **Conversation Studio**: create a
production session, upload character, environment and mastershot references, the
original generation prompt and generated frames, then keep asking about character
consistency, environment continuity, composition, deviations and prompt fixes. IMG QA
keeps the session context, so follow-up questions never need a re-upload, and SQLite
keeps every session, message, report and asset association across backend restarts.

**MVP boundary:** IMG QA evaluates, explains and corrects prompts. It never generates or
edits images.

## Status

**MVP 2 — complete and live-verified** against the Gemini API.

- Workflow launchpad at `/` (the default landing page) with the operation manual, six
  Gemini Gems, four n8n forms, six datasets, two sheet templates and a primary action
  into Conversation Studio; external links open in a new tab
- Production Dashboard at `/dashboard`: session cards with derived titles, real
  asset/message/report counts and latest-message previews, client-side search and sort,
  plus loading, empty and API-error states
- Session review at `/dashboard/:sessionId`: overview, original prompt, role-grouped
  references with labelled previews, the chronological conversation, and every QA
  report / corrected prompt in expandable sections (read-only; continue in Studio to edit)
- Durable persistence: metadata, messages, reports and asset records live in SQLite
  (`backend/.data/imgqa.db`) and image files in `backend/.data/sessions/<id>/`;
  sessions survive backend restarts

- Conversational Studio: production context sidebar (references, generated versions,
  original prompt) plus a chat view with attachments and quick actions
- `/studio/:sessionId` opens that exact session; bare `/studio` resumes the last one.
  The active session id is kept in the URL, `localStorage` only remembers the last opened
  session
- Answers use only the active session; contexts are isolated between sessions
- Replies stay conversational unless you ask for a full QA report or a prompt fix; those
  return the existing QA report and corrected-prompt cards inside the conversation
- Production-intelligence rules: panel-aware character sheets (panel backgrounds are
  not the environment), multi-character and spatial reasoning, shot-size inference from
  the mastershot, `inconclusive` for occluded or out-of-frame elements, version
  comparison across generated images
- The legacy one-shot `POST /api/qa/analyze` endpoint remains operational
- Real-model smoke test: `backend/scripts/smoke_conversation.py`

Live notes (Nov 2026): `gemini-2.5-flash` is retired for new API keys and several flash
models returned capacity 503s at test time, so the default is `gemini-3.1-flash-lite`
(one automatic retry on 429/503). If your key reports a model as unavailable, update
`GEMINI_MODEL` — the 404 message names the replacement.

## Run locally

Backend (Python 3.11+):

```bash
cd backend
python -m venv .venv
.venv/Scripts/activate        # Windows; use source .venv/bin/activate elsewhere
pip install -r requirements.txt
copy .env.example .env        # then set GEMINI_API_KEY
uvicorn app.main:app --reload --port 8000
```

Frontend (Node 18+):

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 to land on the Workflow page. Routes:

| Route                    | Page                                        |
| ------------------------ | ------------------------------------------- |
| `/`                      | Workflow launchpad (default)                |
| `/dashboard`             | Production Dashboard                        |
| `/dashboard/:sessionId`  | Read-only session review                    |
| `/studio`                | Conversation Studio (resumes last session)  |
| `/studio/:sessionId`     | Conversation Studio for one session         |

Vite proxies `/api` to `http://127.0.0.1:8000`, so both servers must be running. The
header shows `API online · key missing` until `GEMINI_API_KEY` is set and the backend
restarted. Navigation is client-side: routing is a small path-based matcher
(`src/router.js`, `pushState`, dynamic `:sessionId` params) with no router dependency.
If you serve the built `dist/` from a static host, configure an SPA fallback so
`/dashboard` and `/studio` routes resolve to `index.html`.

## Configuration

| Variable                 | Default                              | Purpose                              |
| ------------------------ | ------------------------------------ | ------------------------------------ |
| `GEMINI_API_KEY`         | —                                    | Required for any model call          |
| `GEMINI_MODEL`           | `gemini-3.1-flash-lite`              | Vision model                         |
| `GEMINI_TIMEOUT_SECONDS` | `120`                                | Per-call timeout                     |
| `GEMINI_API_BASE`        | `https://generativelanguage.googleapis.com` | Override for proxies/tests    |
| `ALLOWED_ORIGINS`        | `http://localhost:5173,...`          | CORS origins                         |
| `CHAT_HISTORY_MESSAGES`  | `12`                                 | Prior turns replayed as text         |
| `CHAT_MAX_IMAGES`        | `8`                                  | Max images attached to one turn      |
| `CHAT_RECENT_GENERATED`  | `3`                                  | Generated versions sent per turn     |

API keys stay in backend environment variables only; they are never sent to the
frontend or written to logs. Groq is not wired in: a text-only model cannot do image
understanding, and routing image requests to one would silently break QA. Add a
provider layer only after verifying an alternative multimodal model.

## API

### Sessions

| Endpoint                                  | Purpose                                    |
| ----------------------------------------- | ------------------------------------------ |
| `POST /api/sessions`                      | Create a production session (201)          |
| `GET /api/sessions?limit&offset`          | Paginated session summaries (dashboard)    |
| `GET /api/sessions/{id}`                  | Session with assets and messages           |
| `PATCH /api/sessions/{id}`                | Set `original_prompt`                      |
| `GET /api/sessions/{id}/history`          | Message history                            |
| `GET /api/sessions/{id}/reports`          | Stored QA reports with message ids         |
| `POST /api/sessions/{id}/messages`        | Send `{message, asset_ids}` → exchange     |
| `POST /api/sessions/{id}/images`          | Upload `role`, `file`, optional `replaces` |
| `GET /api/sessions/{id}/images/{asset}`   | Serve a stored image                       |
| `DELETE /api/sessions/{id}/images/{asset}` | Remove one image                           |
| `DELETE /api/sessions/{id}`               | Delete the session, metadata and its files |

Image roles are `character`, `environment`, `mastershot` and `generated`. Uploads accept
JPEG/PNG/WebP up to 10 MB. `GET /api/health` → `{ "status": "ok", "ai_configured": bool }`.

A message returns:

```json
{
  "user_message": { "role": "user", "text": "...", "asset_ids": [], "report": null },
  "assistant_message": {
    "role": "assistant",
    "text": "No, the character is not correct ...",
    "report": null,
    "corrected_prompt": null
  }
}
```

`report` appears only when a full QA report is requested (same contract as the legacy
endpoint: checks, severity, expected vs observed evidence, correction strategy).
`corrected_prompt` appears for prompt-fix requests. Errors return `{ "detail": "..." }`:
400/404 for bad context, 429 for rate limits, 502/504 for provider failures, 503 when
the API key is missing.

### Legacy one-shot QA

`POST /api/qa/analyze` (multipart: `character_reference`, `environment_reference`,
`mastershot_reference`, `generated_image`, `original_prompt`) returns the QA report
directly. `inconclusive` is used for hidden or out-of-frame elements; `status` is
`needs_revision` when any check is `failed` or `partial`.

## Conversation context

Each turn sends the saved prompt, up to `CHAT_MAX_IMAGES` labeled images (all references,
the newest `CHAT_RECENT_GENERATED` generated versions and any attachments), and the last
`CHAT_HISTORY_MESSAGES` turns as text. Images are labelled `[C1]`, `[E1]`, `[M1]`,
`[G1]`… so answers can point at a specific reference. Attachments are deduplicated
against the reference set.

## Session persistence

Session metadata, messages, QA reports and asset records live in SQLite at
`backend/.data/imgqa.db` (schema v1, tracked with `PRAGMA user_version` so future
additions can migrate in place). Image bytes stay on disk in
`backend/.data/sessions/<session_id>/<asset_id>.<ext>`; the database stores only stable
asset ids and metadata. `SessionStore` rebuilds a full session from these two sources,
so a backend restart loses nothing. Deleting a session removes its rows (cascade) and
its asset directory. `GET /api/sessions` derives a title from the first user message,
falling back to the original prompt and finally `Untitled Session`; counts come from
real rows, never placeholders.

`backend/scripts/check_persistence.py` proves the round trip without a model call:
create a session, prompt, two assets and two messages, close the store, reopen it and
assert everything is intact and browsable, then delete it.

## Testing

`backend/scripts/smoke_conversation.py` makes real API calls (no mocks). It needs a
running backend with a valid key and sample images named `character.*`,
`environment.*`, `mastershot.*`, `generated.*` (optionally `generated_alt.*`):

```bash
cd backend
.venv/Scripts/python.exe scripts/smoke_conversation.py --images C:/path/to/samples
```

It checks creation, validation errors, uploads, follow-ups without re-upload, report
generation, version comparison, history, session isolation and deletion. Add `--legacy`
to include the one-shot endpoint. `backend/scripts/check_persistence.py` runs without a
model call and verifies SQLite round-trips.

Browser flows were verified with headless Chrome: the 19 Workflow links (exact URLs,
`target="_blank"`, `rel="noopener noreferrer"`), dashboard cards with real counts,
search/sort, card -> detail navigation, report/corrected-prompt rendering, New Session
and Continue in Studio keeping one session id, client-side navigation without document
reloads, refresh on `/dashboard/:id`, unknown-session not-found states, mobile layouts,
and a live backend restart that kept sessions, messages, reports and asset files intact.
The legacy `/api/qa/analyze` endpoint was re-run successfully after the persistence
change. Build: `npm run build` passes.

## Analysis pipeline

1. **Stage A — extraction:** character/environment/mastershot references and prompt →
   checkable requirements (Pydantic-validated).
2. **Stage B — evaluation:** generated image + requirements → per-requirement checks,
   correction strategy and corrected prompt, constrained by a Gemini `responseSchema`.
3. **Conversation:** one request per turn carrying the session context and recent
   history; responses are validated against a chat schema whose optional report embeds
   the QA contract.

Instructions live in `backend/app/prompts/` (`qa_instructions.txt`,
`chat_instructions.txt`).

## Structure

```
img-qa/
├── frontend/          React + Vite + Tailwind
│   └── src/
│       ├── components/  SiteHeader, ChatComposer, ChatMessageBubble, ContextPanel,
│       │                AssetTile, QAReport, CorrectedPrompt, ImageDropzone, ...
│       ├── data/        workflow.js (stage + resource links)
│       ├── pages/       Workflow.jsx, Dashboard.jsx, SessionDetail.jsx,
│       │                ChatStudio.jsx, Studio.jsx (legacy)
│       ├── services/    sessionApi.js, qaApi.js
│       └── router.js    path matcher for /, /dashboard/:id, /studio/:id
└── backend/           FastAPI
    ├── scripts/       smoke_conversation.py, check_persistence.py
    └── app/
        ├── routes/    qa.py, sessions.py
        ├── schemas/   qa_schema.py, chat_schema.py
        ├── services/  vision.py, chat.py, sessions.py, db.py, prompt_builder.py, uploads.py
        └── prompts/   qa_instructions.txt, chat_instructions.txt
```
