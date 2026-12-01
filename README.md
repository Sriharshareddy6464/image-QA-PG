# IMG QA

Conversational AI production supervisor for generated filmmaking frames.

The app opens on a **Production Workflow** launchpad. From there, open the
**Production Dashboard** to revisit any saved work, or go straight to a Studio:
create a **Query Session** (image references, generated frames, visual QA) or a
**Project Session** (screenplay, structured scene scripts, knowledge files, shot
division and prompt workbooks), then keep asking about character consistency,
environment continuity, composition, deviations and prompt fixes. Session context
is kept, so follow-up questions never need a re-upload, and PostgreSQL keeps every
session, message, report and document record across restarts.

**MVP boundary:** IMG QA evaluates, explains and corrects prompts. It never generates or
edits images.

## Status

**MVP 3 — containerised and live-verified** against the Gemini API.

- Two session types, chosen explicitly when creating a session:
  - **Query Session** (green): image references, generated frames, QA chat and reports
  - **Project Session** (red): six production-document categories, document-aware chat
- Dashboard v2 at `/dashboard`: one library of both types with type filters, search,
  sort, green/red card accents, and type-specific destinations
  - `/dashboard/query/:sessionId` — read-only session review
  - `/dashboard/project/:projectId` — read-only project review
- Project Studio at `/projects/:projectId`: upload/replace/remove each document category,
  parsed on upload, with status (`ready` / `failed` / `unsupported`), chat with labelled
  document context, and conflict-transparent answers
- Conversation Studio at `/studio/:sessionId` for query sessions; `/studio` resumes the
  last one. Session ids stay in the URL; `localStorage` only remembers the last opened one
- Durable persistence in **PostgreSQL + pgvector** (SQLAlchemy 2.0 + Alembic), uploaded
  files on disk, health-checked **Redis** provisioned for future caching
- One-command stack: `docker compose up --build`

## Run with Docker Compose

Prerequisites: Docker Desktop (Compose v2).

```bash
cp .env.example .env          # set POSTGRES_PASSWORD (and optionally CORS_ORIGINS)
cp backend/.env.example backend/.env   # set GEMINI_API_KEY
docker compose up --build -d
```

Open http://localhost:8080. The Gemini key is read from `backend/.env`, which is
mounted into the backend container at runtime — it is never baked into an image or
exposed to the frontend.

| Service    | Image                        | Internal        | Host                    |
| ---------- | ---------------------------- | --------------- | ----------------------- |
| `frontend` | multi-stage `nginx:1.27.3-alpine` | `:80`      | `http://localhost:8080` |
| `backend`  | `python:3.11.9-slim-bookworm`     | `:8000`    | `http://127.0.0.1:8000` (debug) |
| `db`       | `pgvector/pgvector:0.8.0-pg17`    | `:5432`    | not published           |
| `redis`    | `redis:7.4.2-alpine`              | `:6379`    | not published           |

Nginx proxies `/api/` to `backend:8000` and serves the SPA with history fallback, so
direct navigation and refresh work on `/dashboard`, `/dashboard/query/:id`,
`/dashboard/project/:id`, `/studio`, `/studio/:id` and `/projects/:id`.

Everyday commands:

```bash
docker compose ps                       # status / health
docker compose logs -f                  # all logs
docker compose logs -f backend          # one service
docker compose down                     # stop, keep volumes (data survives)
docker compose up --build -d backend    # rebuild one service
docker compose exec redis redis-cli ping        # expect PONG
docker compose exec db psql -U imgqa_user -d imgqa \
  -c "SELECT extname FROM pg_extension WHERE extname='vector';"
```

`docker compose down -v` deletes the PostgreSQL volume and must not be used for routine
cleanup.

### Data migration from SQLite

The legacy SQLite database is preserved at `backend/.data/imgqa.db` (bind-mounted at
`/app/.data`). The migration is idempotent and opens the source read-only:

```bash
docker compose run --rm backend python scripts/migrate_sqlite_to_postgres.py
```

It copies sessions, assets, messages (including reports and corrected prompts), projects,
project files and project messages, matches rows on their natural ids so reruns skip
existing rows, resets the `seq` sequences, checks that stored files exist and prints
source/target row counts. The SQLite file is never deleted or modified. Use
`--dry-run` to only print source counts.

### Backup and restore

```bash
docker compose exec -T db pg_dump -U imgqa_user imgqa > imgqa-backup.sql
cat imgqa-backup.sql | docker compose exec -T db psql -U imgqa_user -d imgqa
```

Uploaded files live in `backend/.data/` (bind mount), so they are backed up together with
the repository data or any filesystem backup that includes that folder.

### Volumes

| Volume          | Type        | Mount                    | Contents                     |
| --------------- | ----------- | ------------------------ | ---------------------------- |
| `imgqa_pgdata`  | named       | `db:/var/lib/postgresql/data` | PostgreSQL data + pgvector |
| (bind)          | bind mount  | `./backend/.data:/app/.data`  | SQLite legacy db, session images, project files |

Redis runs without persistence: it is provisioned, health-checked and reachable at
`redis://redis:6379/0`, but application caching is **not yet active**. pgvector is
**enabled only**; no embeddings or similarity search are implemented.

### Troubleshooting

- **Port 8000 busy** — the debug mapping conflicts with a local backend. Stop the local
  server or remove the `ports` entry for `backend`.
- **Backend unhealthy** — `docker compose logs backend`; the entrypoint exits with a clear
  message when `DATABASE_URL` and `POSTGRES_PASSWORD` are both missing.
- **Migrations still running** — the backend retries the database for up to ~60 s; check
  `docker compose ps` and `docker compose logs db`.
- **Key missing** — the header shows `API online · key missing` until `GEMINI_API_KEY` is
  set in `backend/.env` and the backend restarted.
- **Model unavailable** — update `GEMINI_MODEL`; the 404 message names the replacement.

## Run locally (without Docker)

Backend (Python 3.11+):

```bash
cd backend
python -m venv .venv
.venv/Scripts/activate        # Windows; use source .venv/bin/activate elsewhere
pip install -r requirements.txt
copy .env.example .env        # set GEMINI_API_KEY (SQLite is used when DATABASE_URL is unset)
uvicorn app.main:app --reload --port 8000
```

Frontend (Node 18+):

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. Vite proxies `/api` to `http://127.0.0.1:8000`.

Routes:

| Route                                | Page                                        |
| ------------------------------------ | ------------------------------------------- |
| `/`                                  | Workflow launchpad (default)                |
| `/dashboard`                         | Production Dashboard (both session types)   |
| `/dashboard/query/:sessionId`        | Read-only query-session review              |
| `/dashboard/project/:projectId`      | Read-only project review                    |
| `/studio`                            | Conversation Studio (resumes last session)  |
| `/studio/:sessionId`                 | Conversation Studio for one query session   |
| `/projects/:projectId`               | Project Studio (documents + chat)           |

Routing is a small path matcher (`src/router.js`, `pushState`, dynamic params) with no
router dependency.

## Configuration

Compose reads the root `.env`; the backend also reads `backend/.env`.

| Variable                 | Default                              | Purpose                              |
| ------------------------ | ------------------------------------ | ------------------------------------ |
| `POSTGRES_DB`            | `imgqa`                              | Database name                        |
| `POSTGRES_USER`          | `imgqa_user`                         | Database user                        |
| `POSTGRES_PASSWORD`      | — (required)                         | Database password; also builds `DATABASE_URL` |
| `DATABASE_URL`           | built from `POSTGRES_*`              | Full SQLAlchemy URL; SQLite when unset outside Docker |
| `REDIS_URL`              | `redis://redis:6379/0` in Compose    | Redis connection                     |
| `GEMINI_API_KEY`         | —                                    | Required for any model call          |
| `GEMINI_MODEL`           | `gemini-3.1-flash-lite`              | Vision model                         |
| `GEMINI_TIMEOUT_SECONDS` | `120`                                | Per-call timeout                     |
| `GEMINI_API_BASE`        | `https://generativelanguage.googleapis.com` | Override for proxies/tests    |
| `CORS_ORIGINS`           | `http://localhost:8080`              | Browser origins                      |
| `CHAT_HISTORY_MESSAGES`  | `12`                                 | Prior turns replayed as text         |
| `CHAT_MAX_IMAGES`        | `8`                                  | Max images attached to one turn      |
| `CHAT_RECENT_GENERATED`  | `3`                                  | Generated versions sent per turn     |
| `MAX_DOCUMENT_BYTES`     | `25 MB`                              | Upload limit for production documents |
| `DOC_CONTEXT_CHAR_CAP`   | `16000`                              | Document context budget per turn     |
| `DOC_EXCERPT_CHAR_CAP`   | `4000`                               | Per-document excerpt cap             |

API keys stay in backend environment variables only; they are never sent to the frontend
or written to logs. Never prefix a server secret with `VITE_`.

## API

### Sessions (query)

| Endpoint                                  | Purpose                                    |
| ----------------------------------------- | ------------------------------------------ |
| `POST /api/sessions`                      | Create a query session (201)               |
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
JPEG/PNG/WebP up to 10 MB.

### Projects

| Endpoint                                      | Purpose                                  |
| --------------------------------------------- | ---------------------------------------- |
| `POST /api/projects`                          | Create a project session (201)           |
| `GET /api/projects?limit&offset`              | Paginated project summaries              |
| `GET /api/projects/{id}`                      | Project with files and messages          |
| `DELETE /api/projects/{id}`                   | Delete the project and its stored files  |
| `POST /api/projects/{id}/files`               | Upload `category`, `file`, optional `replaces` |
| `GET /api/projects/{id}/files`                | List files with processing status        |
| `GET /api/projects/{id}/files/{file}`         | Download the original upload             |
| `DELETE /api/projects/{id}/files/{file}`      | Remove one file                          |
| `GET /api/projects/{id}/history`              | Message history                          |
| `POST /api/projects/{id}/messages`            | Send `{message}` → exchange              |

Categories: `screenplay`, `structured_scene_script`, `knowledge_file`, `shot_division`,
`mastershot_prompts`, `production_shot_prompts`. Supported formats: `.pdf`, `.docx`,
`.txt`, `.md`, `.json`, `.xlsx`, `.csv` (the mastershot/production prompt workbooks are
`.xlsx`/`.csv`). Parsing uses pypdf, python-docx, openpyxl, csv and json; `.xls` is
rejected with a clear error asking for `.xlsx`.

### Health

`GET /api/health` →

```json
{
  "status": "ok",
  "ai_configured": true,
  "database_ok": true,
  "redis_configured": true,
  "redis_ok": true
}
```

`status` is `degraded` when a `SELECT 1` against the database fails. `ai_configured`
reports configuration only, not live provider reachability.

### Legacy one-shot QA

`POST /api/qa/analyze` (multipart: `character_reference`, `environment_reference`,
`mastershot_reference`, `generated_image`, `original_prompt`) returns the QA report
directly. `inconclusive` is used for hidden or out-of-frame elements; `status` is
`needs_revision` when any check is `failed` or `partial`.

## Persistence and migration

All metadata lives in PostgreSQL through SQLAlchemy 2.0 typed models
(`backend/app/models.py`) with Alembic migrations in `backend/alembic/`. The backend runs
`command.upgrade(config, "head")` at startup, retrying while the database becomes ready;
concurrent replicas are not supported (one backend service by design). Uploaded files stay
on disk: session images at `backend/.data/sessions/<session_id>/<asset_id>.<ext>` and
project files at `backend/.data/projects/<project_id>/<project_file_id><ext>`.

Deleting a session or project removes its rows via `ON DELETE CASCADE` and its files from
disk. Titles are derived from the first user message, falling back to
`Untitled Session` / `Untitled Project`; all counts come from real rows.

Legacy SQLite data is migrated with
`backend/scripts/migrate_sqlite_to_postgres.py` (see above); the SQLite database is left
untouched.

## Testing

- `backend/scripts/check_projects.py` — project upload/parse/chat/dedupe assertions with
  a local store (18 checks).
- `backend/scripts/check_persistence.py` — SQLite round-trip without a model call (local
  dev only).
- `backend/scripts/smoke_conversation.py` — real API calls; needs a running backend, a
  valid key and sample images named `character.*`, `environment.*`, `mastershot.*`,
  `generated.*`.
- Container verification (Dec 2026): all four services healthy; `/api/health` reports
  database and Redis OK; pgvector extension present; SQLite migration copied 5 sessions,
  4 assets, 2 messages (1 report, 1 corrected prompt), 1 project, 2 project files and 4
  project messages; image and project-file downloads returned 200 through Nginx; a real
  Gemini project-chat call answered from an uploaded screenplay; cascade deletes removed
  child rows and files; the stack survived `docker compose down` + `up` with all data and
  files intact; `npm run build` passes.

## Analysis pipeline

1. **Stage A — extraction:** character/environment/mastershot references and prompt →
   checkable requirements (Pydantic-validated).
2. **Stage B — evaluation:** generated image + requirements → per-requirement checks,
   correction strategy and corrected prompt, constrained by a Gemini `responseSchema`.
3. **Query conversation:** one request per turn carrying labeled images and recent history.
4. **Project chat:** one request per turn carrying labeled document excerpts within a
   character budget, with explicit truncation disclosure and untrusted-content rules.

Instructions live in `backend/app/prompts/`.

## Structure

```
img-qa/
├── docker-compose.yml      frontend, backend, db (pgvector), redis
├── .env.example            Compose settings (placeholders only)
├── frontend/               React + Vite + Tailwind, built and served by Nginx
│   ├── Dockerfile          multi-stage node build -> nginx
│   ├── nginx.conf          /api/ proxy + SPA fallback
│   └── src/
│       ├── components/     SiteHeader, NewSessionControl, ChatComposer, QAReport, ...
│       ├── data/           workflow.js, projectFiles.js (six categories)
│       ├── pages/          Workflow, Dashboard, SessionDetail, ProjectDetail,
│       │                   ChatStudio, ProjectStudio
│       ├── services/       sessionApi.js, projectApi.js, qaApi.js
│       └── router.js       path matcher for /, /dashboard/*, /studio/*, /projects/*
└── backend/                FastAPI
    ├── Dockerfile          non-root Python image, startup migrations
    ├── alembic/            versioned schema migrations
    ├── scripts/            migration, project checks, smoke tests
    └── app/
        ├── routes/         qa.py, sessions.py, projects.py
        ├── schemas/        qa_schema.py, chat_schema.py, project_schema.py
        ├── services/       database.py, sessions.py, projects.py, documents.py,
        │                   project_chat.py, chat.py, vision.py, cache.py
        └── prompts/        qa_instructions.txt, chat_instructions.txt,
                            project_chat_instructions.txt
```
