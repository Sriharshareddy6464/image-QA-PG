# IMG QA

Conversational AI production supervisor for generated filmmaking frames.

The app opens on a **Production Workflow** launchpad. From there, open the
**Production Dashboard** to revisit any saved work, or go straight to a Studio:
create a **Query Session** (image references, generated frames, visual QA) or a
**Project Session** (screenplay, structured scene scripts, knowledge files, shot
division and prompt workbooks) — or a **Batch Session** (scripts, descriptions,
references and shot workbooks that resolve into deterministic prompts). Session
context is kept, so follow-up questions never need a re-upload, and PostgreSQL
keeps every session, message, report and document record across restarts.

**MVP boundary:** IMG QA evaluates, explains and corrects prompts. It never generates or
edits images.

## Status

**v0.7 — containerised and live-verified** against the Gemini API and local CV.

- Three session types, chosen explicitly when creating a session:
  - **Query Session** (green): image references, generated frames, QA chat, reports and
    local CV evidence per asset
  - **Batch Session** (yellow): six production upload categories, scene resolution,
    production intelligence and deterministic six-section prompts
  - **Project Session** (red): six production-document categories, document-aware chat
- Dashboard v2 at `/dashboard`: one library of both types with type filters, search,
  sort, green/yellow/red card accents, and type-specific destinations
  - `/dashboard/query/:sessionId` — read-only session review
  - `/dashboard/batch/:batchId` — read-only batch review
  - `/dashboard/project/:projectId` — read-only project review
- Project Studio at `/projects/:projectId`: upload/replace/remove each document category,
  parsed on upload, with status (`ready` / `failed` / `unsupported`), chat with labelled
  document context, and conflict-transparent answers
- Batch Studio at `/batches/:batchId`: per-category uploads, job queue with retry, scene
  detail, prompt generation/copy/download and batch conversation
- Conversation Studio at `/studio/:sessionId` for query sessions; `/studio` resumes the
  last one. Session ids stay in the URL; `localStorage` only remembers the last opened one
- Local computer vision on query frames (OpenCV quality/palette, pinned local
  YOLOX-Nano ONNX object detection, optional OCR and MediaPipe faces) and a keyless
  reply path built from those measurements
- Persistent object-detection evidence per asset and run (`detection_runs` /
  `detection_objects`, M3.3): immutable run history, accepted/filtered separation,
  Query/Batch read APIs and a compact green/amber detection panel with history
  selection and a structured detection inspector
- Durable persistence in **PostgreSQL + pgvector** (SQLAlchemy 2.0 + Alembic), uploaded
  files on disk, **Redis** job queue with a thread-pool fallback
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
| `CV_ENABLED`             | `true`                               | Master switch for local CV evidence  |
| `CV_DEVICE`              | `auto`                               | `cpu`, `cuda` or `auto` for resolved device |
| `CV_AUTO_ANALYZE_QUERY`  | `true`                               | Analyze query uploads on arrival     |
| `CV_IMAGE_MAX_DIMENSION` | `2048`                               | Downscale before CV measurements     |
| `CV_PIPELINE_VERSION`    | `1.1`                                | Recorded on every analysis run       |
| `CV_MODEL_DIR`           | `.data/models`                       | Preferred location for local weights |
| `CV_DETECTION_ENABLED`   | `true`                               | Pinned YOLOX-Nano ONNX detection stage |
| `YOLO_ENABLED`           | `true`                               | Legacy alias; `false` also disables detection |
| `CV_DETECTION_CONFIDENCE` | `0.25`                              | Detection acceptance threshold       |
| `CV_DETECTION_CANDIDATE_FLOOR` | `0.05`                         | Candidate floor before NMS (clamped to acceptance) |
| `CV_DETECTION_MIN_SIZE_PX` | `16`                               | Minimum box side in original pixels  |
| `CV_DETECTION_NMS_IOU`   | `0.45`                               | Class-aware NMS IoU threshold        |
| `CV_DETECTION_MAX_DETECTIONS` | `80`                            | Accepted detection cap; overflow reported as truncated |
| `CV_DETECTION_CLASSES`   | empty                                | Optional allowlist; prefix `-`/`!` for denylist |
| `CV_DETECTION_MODEL_ID`  | `yolox-nano-onnx-0.1.1rc0`           | Detector model identifier            |
| `CV_DETECTION_MODEL_VERSION` | `0.1.1rc0`                       | Detector model version               |
| `CV_DETECTION_MODEL_DIR` | `CV_MODEL_DIR/detection`             | Pinned artifact directory            |
| `CV_DETECTION_ARTIFACT`  | `yolox_nano.onnx`                    | Pinned artifact filename (no inference-time download) |
| `CV_DETECTION_SHA256`    | pinned YOLOX-Nano SHA-256            | Expected artifact checksum           |
| `CV_DETECTION_LICENSE`   | `Apache-2.0`                         | Repository license (see provenance caveat) |
| `CV_DETECTION_SOURCE`    | pinned YOLOX `0.1.1rc0` release URL  | Recorded artifact source             |
| `CV_SEGMENTATION_CONFIDENCE` | `0.25`                           | YOLO segmentation threshold          |
| `CV_INFERENCE_IMAGE_SIZE` | `960`                               | Legacy setting retained for compatibility |
| `CV_PROCESSING_TIMEOUT_SECONDS` | `120`                          | Deadline before optional modules are skipped |
| `OCR_ENABLED`            | `true`                               | Text extraction when installed       |
| `MEDIAPIPE_ENABLED`      | `true`                               | Face landmarks when installed        |
| `SEGMENTATION_ENABLED`   | `false`                              | Person segmentation when installed   |
| `DEPTH_ESTIMATION_ENABLED` | `false`                            | Optional depth evidence              |
| `JOB_QUEUE_KEY`          | `imgqa:jobs`                         | Redis list used by the worker        |
| `JOB_WORKER_ENABLED`     | `true`                               | Run the in-process job worker        |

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
| `POST /api/sessions/{id}/images/{asset}/analyze` | Queue a local CV re-analysis (202)  |
| `GET /api/sessions/{id}/images/{asset}/analysis` | Latest analysis for one asset      |
| `GET /api/sessions/{id}/analyses`         | Latest analysis per asset                  |
| `GET /api/sessions/{id}/images/{asset}/detections?run_id=` | Latest or selected detection run with accepted/filtered objects (`/assets/{asset}/detections` alias) |
| `GET /api/sessions/{id}/images/{asset}/detection-runs` | Detection run history, newest first (`/assets/{asset}/detection-runs` alias) |
| `GET /api/sessions/{id}/images/{asset}/detection-runs/{run_id}` | One historical or latest detection run (`/assets/{asset}/detection-runs/{run_id}` alias) |
| `DELETE /api/sessions/{id}/analyses/{asset}` | Remove one stored analysis and its detection history |
| `DELETE /api/sessions/{id}/images/{asset}` | Remove one image and its detection history  |
| `DELETE /api/sessions/{id}`               | Delete the session, metadata and its files |

Image roles are `character`, `environment`, `mastershot` and `generated`. Uploads accept
JPEG/PNG/WebP up to 10 MB. With `CV_AUTO_ANALYZE_QUERY=true`, uploads queue a local
analysis automatically; without an API key the chat answers from those measurements and
states its limits instead of calling a model.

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

### Batch sessions

| Endpoint                                              | Purpose                                   |
| ----------------------------------------------------- | ----------------------------------------- |
| `POST /api/batches`                                   | Create a batch session (201)              |
| `GET /api/batches?limit&offset`                       | Paginated batch summaries                 |
| `GET /api/batches/{id}`                               | Batch with assets and messages            |
| `DELETE /api/batches/{id}`                            | Delete the batch and its stored files     |
| `POST /api/batches/{id}/assets`                       | Upload `category`, `kind`, `file`, optional `replaces`, `active` |
| `GET /api/batches/{id}/assets`                        | List assets with processing status        |
| `GET /api/batches/{id}/assets/{asset}`                | Download one upload                       |
| `DELETE /api/batches/{id}/assets/{asset}`             | Remove one asset and its detection history |
| `POST /api/batches/{id}/assets/{asset}/activate`      | Make a version active                     |
| `GET /api/batches/{id}/assets/{asset}/detections?run_id=` | Latest or selected detection run for an image asset |
| `GET /api/batches/{id}/assets/{asset}/detection-runs` | Detection run history for an asset, newest first |
| `GET /api/batches/{id}/assets/{asset}/detection-runs/{run_id}` | One historical or latest detection run for an asset |
| `POST /api/batches/{id}/process`                      | Queue parsing for uploaded assets         |
| `GET /api/batches/{id}/processing`                    | Job list with status and results          |
| `GET /api/batches/{id}/processing/{job}`              | One job                                   |
| `POST /api/batches/{id}/processing/{job}/retry`       | Re-queue a failed job                     |
| `GET /api/batches/{id}/scenes`                        | Resolved scenes                           |
| `GET /api/batches/{id}/scenes/{sceneRef}`             | Scene detail with characters, environment, shots, warnings |
| `GET /api/batches/{id}/intelligence`                  | Characters, environments, references, conflicts |
| `POST /api/batches/{id}/scenes/{sceneRef}/prompts`    | Generate and store a six-section prompt   |
| `GET /api/batches/{id}/prompts`                       | Prompt history                            |
| `GET /api/batches/{id}/messages` / `POST`             | Batch conversation; prompt requests are stored |

Upload categories and kinds:

- `scripts` — `screenplay_script` (`.pdf`, `.docx`, `.txt`, `.md`), `structured_script`
  (`.json`, `.xlsx`, `.csv`)
- `descriptions` — `character_description`, `environment_description`,
  `supporting_knowledge` (`.pdf`, `.docx`, `.txt`, `.md`, `.json`)
- `references` — `character_reference`, `environment_reference` (`.jpg`, `.jpeg`, `.png`,
  `.webp`); filenames are matched to known entity names
- `mastershot_excel` — `mastershot_excel` (`.xlsx`, `.csv`)
- `mastershot_images` — `mastershot_image` (images)
- `production_shots_excel` — `production_shots_excel` (`.xlsx`, `.csv`)

Structured descriptions use heading blocks (`NAME:` or `## NAME`) with fields such as
`appearance`, `costume`, `layout`, `lighting` and `atmosphere`; unknown formats yield no
invented entities. Prompts always contain `01. INSTRUCTION`, `02. RULES & REGULATIONS`,
`03. REFERENCE LIST`, `04. PROMPT 1`, `05. PROMPT N` and `06. NEGATIVE PROMPT`, and
structured processing never needs an API key.

### Health

`GET /api/health` →

```json
{
  "status": "ok",
  "ai_configured": true,
  "text_model": {
    "provider": "gemini-text",
    "configured": true,
    "required_for_structured_operations": false
  },
  "database_ok": true,
  "redis_configured": true,
  "redis_ok": true,
  "job_queue": { "mode": "redis", "depth": 0 },
  "computer_vision": {
    "enabled": true,
    "pipeline_version": "1.1",
    "device": "auto",
    "device_detail": {
      "selected": "cpu",
      "cuda_available": false,
      "fallback": false,
      "reason": "torch is not installed; running on CPU."
    },
    "modules": {
      "opencv": "ready",
      "yolo": "ready",
      "segmentation": "disabled",
      "ocr": "unavailable",
      "mediapipe": "unavailable",
      "depth": "disabled",
      "classification": "ready"
    },
    "module_details": {
      "opencv": {
        "status": "ready",
        "version": "4.10.0",
        "device": "cpu",
        "verified": true,
        "error": null
      },
      "yolo": {
        "status": "ready",
        "model": "yolox-nano-onnx-0.1.1rc0",
        "model_version": "0.1.1rc0",
        "framework": "onnxruntime",
        "framework_version": "1.20.1",
        "license": "Apache-2.0",
        "sha256": "c789161e…18a0b7d",
        "verified": true,
        "failure_reasons": []
      }
    }
  }
}
```

`status` is `degraded` when a `SELECT 1` against the database fails. `ai_configured`
reports configuration only, not live provider reachability. `job_queue.mode` is `redis`
when a ping succeeds and `local` otherwise (thread-pool fallback). CV modules report
`ready`, `unavailable` (package or artifact missing), `disabled` or `failed`; the base
image ships OpenCV and ONNX Runtime, while OCR, MediaPipe and segmentation need
`requirements-cv.txt`. The YOLOX-Nano artifact is provisioned explicitly and never
downloaded at inference time.

`computer_vision` keeps the original `modules` string map and adds detail alongside it
(`module_details` is abbreviated above; it always contains all seven modules plus
classification details):

- `module_details.<id>` — `status` (`available`, `ready`, `loading`, `unavailable`,
  `failed`, `disabled`), `installed`, `availability`, `model`, `version`, `device`,
  `error`, `note`, `verified`. OpenCV is smoke-tested, and the `yolo` entry reports
  `ready` only after artifact existence, size and SHA-256 checks, ONNX Runtime import,
  session/shape initialization and a warmup inference all pass; it also exposes model
  provenance, coordinate space, class coverage, identity scope and failure reasons.
  OCR reports `ready` only after the tesseract binary answers a version check. The
  tesseract binary is installed in the image, but `pytesseract` is optional, so OCR
  stays `unavailable` until `requirements-cv.txt` is installed. `classification`
  reports `ready` only after the local CLIP model performed at least one inference. The
  backend image installs
  `requirements-classifier.txt` on each build; classifier weights are stored under the
  `.data` bind mount. Missing files or runtime errors are reported honestly and do not
  trigger inference-time downloads.
- `device_detail` — the real selection behind `CV_DEVICE`: `selected` (`cpu` or a GPU
  index), `cuda_available`, `cuda_runtime`, device names and a fallback reason. CUDA is
  used only when torch reports a working runtime; otherwise the engine runs on CPU.
- `capabilities` — which operations are implemented versus planned in the visual
  intelligence roadmap (`docs/milestones/visual-intelligence-audit.md`).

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

M3.3 adds `detection_runs` and `detection_objects` (Alembic revision
`0003_detection_evidence`). Runs are immutable per processing attempt with a unique
`(scope, asset_id, job_id, job_attempt)` index, parent FKs to sessions/batches with
cascade, and per-run objects for accepted and filtered detections. Existing session,
batch, project, analysis and visual-evidence rows are not rewritten; migration is
additive and inspection-guarded on startup or via `alembic upgrade head`. The SQLite
database is left untouched.

Legacy SQLite data is migrated with
`backend/scripts/migrate_sqlite_to_postgres.py` (see above); the SQLite database is left
untouched.

## Testing

- `backend/scripts/check_projects.py` — project upload/parse/chat/dedupe assertions with
  a local store (18 checks).
- `backend/scripts/check_persistence.py` — SQLite round-trip without a model call (local
  dev only).
- `backend/scripts/check_batch.py` — live batch check: uploads all six categories, runs
  the queue, resolves scenes and verifies a six-section prompt (17 checks).
- `backend/scripts/check_cv.py` — live local-CV check with a synthetic frame: analysis,
  manual re-run and, when no key is configured, the keyless chat reply (13 checks).
- `backend/scripts/check_cv_foundation.py` — M1 foundation checks without external
  services: valid/large/corrupt/empty preprocessing, source-byte immutability,
  coordinate mapping, engine provenance, registry honesty, device CPU fallback and
  the extended health payload (add `--base-url` to check a live backend).
- `backend/scripts/check_detection.py` — M3.2 checks with real local YOLOX-Nano
  inference: artifact/runtime/warmup readiness, taxonomy, fixture pipeline runs,
  original-pixel/EXIF/downscale coordinate mapping, deterministic IDs/order,
  confidence/min-size/class/max-detection filtering and candidate accounting, failure
  isolation/recovery, registry/health compatibility and optional HTTP session evidence
  (add `--base-url` to run the HTTP checks).
- `backend/scripts/check_detection_persistence.py` — M3.3 checks: isolated SQLite
  migration/schema/indexes/FKs, run/object mapping, ownership, history, idempotency,
  rollback, concurrency, cleanup/cascade, honest failed/disabled/empty runs and worker
  Query/Batch isolation/retry; add `--postgres` for the Compose PostgreSQL schema/store
  checks (FK enforcement, queryable JSON, reconnect) and `--base-url` for live Query/Batch
  detection APIs, errors, re-analysis history and cleanup.
- `backend/scripts/check_classification.py` — M2 checks: metadata-only asset-role
  mapping, real CLIP predictions on the seven fixtures in
  `backend/scripts/fixtures/classification/`, confidence/uncertainty gating, person
  count provenance, same-image role/content separation, OpenCV fallback and failure
  isolation (add `--base-url` to verify persisted query evidence and keyless chat).
- `backend/scripts/benchmark_classification.py` — compares CLIP, MobileNetV2-050
  and the OpenCV fallback on the fixtures; measured results are in
  `docs/evaluations/visual-classification-evaluation.md`.
- `backend/scripts/smoke_conversation.py` — real API calls; needs a running backend, a
  valid key and sample images named `character.*`, `environment.*`, `mastershot.*`,
  `generated.*`.
- Container verification (Dec 2026): all four services healthy; `/api/health` reports
  the text provider, Redis queue, CV modules, registry details and the resolved device;
  `check_batch.py`, `check_cv.py` and `check_cv_foundation.py` pass against the Compose
  stack; `check_cv.py` also passed against a keyless local instance (SQLite, thread-pool
  queue); the dashboard shows green query, yellow batch and red project cards; prompt
  generation was exercised through the Batch Studio UI; earlier runs migrated legacy
  SQLite data and survived `docker compose down` + `up`; `npm run build` passes.

Run the foundation checks inside the backend container:

```bash
docker compose exec -T backend sh -c \
  'export PYTHONPATH=/app && python scripts/check_cv_foundation.py \
   --base-url http://127.0.0.1:8000'
```

## Visual intelligence foundation (M0/M1)

The roadmap is documented in `docs/milestones/visual-intelligence-audit.md` (M0). M1 adds the
foundation the later milestones build on:

- `services/cv/preprocess.py` — byte validation, decode, long-edge downscale and a
  record of original dimensions, scale and transformations. Source bytes are never
  modified; `to_source_pixels` / `to_source_bbox` map analysis coordinates back.
- `services/cv/device.py` — resolves `CV_DEVICE` against real torch/CUDA facts and
  falls back to CPU with a stated reason.
- `services/cv/registry.py` — per-module registry with status, model, version, device,
  artifact location and error. Only modules that pass a functional check report
  `ready`; installed packages alone report `available`.
- `services/cv/engine.py` — `VisualIntelligenceEngine` keeps module code separate,
  records `pipeline_version`, enforces `CV_PROCESSING_TIMEOUT_SECONDS` between stages
  and marks remaining optional modules `skipped` instead of failing the asset.

## Classification (M2)

M2 adds two independent layers, documented with benchmark measurements in
`docs/evaluations/visual-classification-evaluation.md`:

- `services/cv/asset_role.py` — maps explicit upload metadata to an application role
  (`character_reference`, `environment_reference`, `mastershot`, `production_shot`,
  `document`, `other`, or `unknown` when context is insufficient). Query upload roles
  (`character`, `environment`, `mastershot`, `generated`), batch asset kinds and
  project documents map deterministically; pixels are never used, and existing upload
  categories and session behavior are unchanged.
- `services/cv/classifier.py` — optional local zero-shot CLIP ViT-B/32 int8 ONNX for
  observable visual content (indoor/outdoor, architecture, landscape,
  photograph/illustration, day/night, person presence, document page). Per-group
  confidences below `CV_CLASSIFICATION_MIN_CONFIDENCE` stay marked uncertain; person
  count is taken only from accepted object-detection person boxes when the detection
  stage is `ok`. When the model or packages are missing, deterministic OpenCV
  measurements return a `partial` result with zero confident labels and the pipeline
  continues.

Engine evidence keeps `asset_role` and `classification` as separate sections, and chat
evidence/replies present the role (from upload metadata) separately from measured visual
content. Query uploads pass `{"source": "query", "category": role}` and batch image
assets pass `{"source": "batch", "category": kind}`. Content labels never identify
fictional characters or infer story roles.

Provision classifier files once if they are not already present:

```bash
cd backend
python scripts/download_classifier_model.py
```

The model files land in bind-mounted `backend/.data/models/clip` and survive image
rebuilds. The backend image now includes the classifier runtime, so no post-rebuild
`pip install` is needed. If weights are absent, analysis continues with OpenCV evidence
and classification reported as `unavailable`/`partial`.

Segmentation artifacts, geometry, tracking, embeddings and visual comparison remain
future milestones; the health `capabilities` map reports them as planned rather than
implying they exist.

## Object detection (M3.2)

M3.2 adds the pinned local **YOLOX-Nano ONNX** detector as a separate `detections`
evidence stage, documented in `docs/milestones/m3-detection-contract.md` (candidate evaluation in
`docs/evaluations/object-detection-evaluation.md`):

- No inference-time downloads: readiness requires the pinned artifact at
  `CV_DETECTION_MODEL_DIR/yolox_nano.onnx` to exist with the expected size and SHA-256,
  then ONNX Runtime import, session/shape initialization and warmup inference to pass.
  Failures degrade to structured `unavailable`/`failed` evidence while the rest of the
  CV pipeline continues.
- Provision the artifact explicitly (it is stored under bind-mounted `.data/models`):
  ```bash
  docker compose exec -T backend sh -c \
    'export PYTHONPATH=/app && python scripts/download_detection_model.py --selected'
  ```
- `detections` preserves legacy `model`, `threshold`, `coordinate_space`,
  `analysis_size`, `bbox_pixels` in analysis pixels and `counts.total/person`, and adds
  model provenance (version, runtime, SHA-256, license/source and license caveat),
  canonical original-image `bbox_source_pixels` and normalized coordinates mapped
  through `services/cv/preprocess.py`, deterministic `det_0001…` IDs/order,
  `filtered_detections`, candidate/NMS/application accounting with preserved
  `filter_reasons`, COCO-80 taxonomy groups and explicit `door`/`window`/`building`
  unsupported coverage.
- Person detection is generic bounding boxes only: no character identity, face
  recognition, names or tracking. Small/distant/blurry/occluded objects can be missed;
  missing detections are not proof of absence. Segmentation, depth, tracking and
  embeddings remain out of scope.
- `CV_PIPELINE_VERSION` is `1.1`; `/api/health` remains backward compatible with the
  original seven module keys and exposes detector provenance in module details and
  `capabilities.object_detection`.

## Persistent object detection evidence (M3.3)

M3.3 persists M3.2 detection evidence without changing M3.2 field names, thresholds,
NMS, taxonomy, coordinate semantics or candidate accounting, and without changing legacy
Query/Batch evidence, chat or prompt behavior. Full schema and examples are in
`docs/milestones/m3-detection-contract.md` §12.

- **Tables:** `detection_runs` (immutable run per attempt: scope/parent/asset/job IDs,
  status, model/pipeline versions, provenance/readiness/preprocessing, counts,
  accounting, error/degradation, timestamps) and `detection_objects` (run FK, stable
  detection ID, decision accepted/filtered, class/group/confidence, analysis-pixel,
  source-pixel and normalized bboxes, centroid, area ratio, filter reasons). JSON is
  bounded metadata in Text columns; no images/tensors.
- **Lifecycle:** Query upload analysis and manual re-analysis persist runs per job (new
  re-analysis job → new run). Batch image assets persist per asset with the existing job
  ID/attempt; retry increments the attempt and creates a new run while old runs remain
  retrievable. The unique attempt index prevents duplicate rows for one attempt, and
  failed/disabled/empty detection stages are stored honestly (`ok`, `disabled`, `skipped`,
  `unavailable`, `failed`). Detection failures never block other CV stages or legacy
  analysis; one failed batch asset does not affect siblings.
- **APIs:** Query uses `/api/sessions/{id}/images/{asset}/detections`,
  `.../detection-runs`, `.../detection-runs/{run_id}` (with `/assets/{asset}/...` aliases);
  Batch uses `/api/batches/{id}/assets/{asset}/detections`, `.../detection-runs`,
  `.../detection-runs/{run_id}`. `run_id` selects history; ownership/parent mismatches and
  missing IDs return 404. Empty `ok` runs return 200 with zero counts.
- **Frontend:** `DetectionEvidence` in Query `AnalysisPanel` (green) and Batch image rows
  (amber) shows status, model/provenance, accepted/person/other counts, threshold,
  timestamps, non-ok errors, historical run selector and an expandable structured
  inspector. M3.5 adds the source-image SVG overlay described below.
- **Migration:** additive Alembic revision `0003_detection_evidence`; applied at startup
  or via `alembic upgrade head`. Do not reset databases or remove volumes; existing rows
  and the SQLite file remain intact.
- **Verification:** `check_detection_persistence.py` direct (isolated SQLite/worker
  48 PASS), with `--postgres --base-url` against Compose PostgreSQL (130 PASS, 0 FAIL,
  0 SKIP), plus a real `docker compose restart db` persistence check. Existing
  M2/M3.2/CV/Query/Batch/Project regressions passed unchanged; frontend build passed and
  the Query/Batch panels were browser-checked (status/counts/model/history/inspector,
  green vs amber accents); see `docs/milestones/m3-detection-contract.md` §12.5 for exact counts.

## Detection overlays (M3.5)

Query analysis and Batch render the original image with an SVG box layer using normalized
source-image coordinates. Accepted boxes are solid; filtered boxes are dashed and shown
behind a toggle. Selecting a detection row or box label highlights the same detection;
labels include its ID, class, confidence and filtered reason. The image URL still serves
the original asset. There is no backend preview endpoint: the SVG layer is sufficient
and never writes or changes the source image. Labels are placed independently from box
size and clamped inside the image edge. See `frontend/src/components/DetectionOverlay.jsx`.

## Analysis pipeline

1. **Stage A — extraction:** character/environment/mastershot references and prompt →
   checkable requirements (Pydantic-validated).
2. **Stage B — evaluation:** generated image + requirements → per-requirement checks,
   correction strategy and corrected prompt, constrained by a Gemini `responseSchema`.
3. **Query conversation:** one request per turn carrying labeled images and recent history.
4. **Local CV (query):** OpenCV measures sharpness, exposure, contrast, edge density,
   orientation and a k-means palette; pinned local YOLOX-Nano ONNX object detection
   adds bounding boxes with original-image coordinates, accounting and filter reasons;
   optional OCR and MediaPipe faces add evidence. Preprocessing records original
   dimensions and scale, missing modules/artifacts stay explicit and modules past the
   processing deadline are marked skipped. Results are stored per asset and re-runnable.
   Without an API key the reply is composed locally from these facts and names its
   limits.
5. **Project chat:** one request per turn carrying labeled document excerpts within a
   character budget, with explicit truncation disclosure and untrusted-content rules.
6. **Batch pipeline:** hybrid document parsing (screenplay, structured scripts, shot
   tables, description headings) merges scene sources and records conflicts; production
   intelligence links characters, environments, shots and filename-matched references;
   the deterministic prompt engine emits the six-section prompt with PASS / WARNING /
   NEEDS_REVIEW / BLOCKED status. Structured operations need no model provider.

Instructions live in `backend/app/prompts/`.

## Structure

```
img-qa/
├── docker-compose.yml      frontend, backend, db (pgvector), redis
├── .env.example            Compose settings (placeholders only)
├── docs/
│   ├── README.md           index of documentation folders
│   ├── planning/           original planning notes and specs (historical)
│   ├── milestones/         M0-M3 audits, contracts, plans, and closure reports
│   ├── evaluations/        object detection and classification benchmarks
│   ├── guides/             knowledge base and query sorting guides
│   └── sample-images/      generated sample PNGs for detection fixtures
├── frontend/               React + Vite + Tailwind, built and served by Nginx
│   ├── Dockerfile          multi-stage node build -> nginx
│   ├── nginx.conf          /api/ proxy + SPA fallback
│   ├── scripts/            mock-query-api.mjs, check-overlay-headless.mjs
│   └── src/
│       ├── components/     SiteHeader, NewSessionControl, ChatComposer, QAReport,
│       │                   AnalysisPanel, DetectionEvidence, DetectionOverlay, AssetTile, ...
│       ├── data/           projectFiles.js, batchFiles.js
│       ├── features/
│       │   └── query/      QuerySourceView, QueryFilesView, QueryCheckView,
│       │                   QueryRedoView, QueryRecheckView, QueryStepBar,
│       │                   WorkspaceShell (unified Studio frame),
│       │                   SessionTitleEditor, shotDisplay, fileValidation
│       ├── pages/          QueryDashboard (home /), Workspace (Query studio),
│       │                   BatchStudio, ProjectStudio, ChatStudio (Old chat),
│       │                   Dashboard, SessionDetail, ProjectDetail, BatchDetail,
│       │                   Studio
│       ├── services/       queryStore.js, sessionApi.js, projectApi.js,
│       │                   batchApi.js, qaApi.js
│       ├── utils/          detectionGeometry.js and unit tests
│       └── router.js       path matcher for / (Dashboard), /studio/query/*,
│                           /studio/batch/:id, /studio/project/:id,
│                           /studio/chat/:id, plus redirects for legacy routes
└── backend/                FastAPI
    ├── Dockerfile          non-root Python image, startup migrations, CV system libs
    ├── requirements.txt    core API, database, and document dependencies
    ├── requirements-cv.txt optional OCR / MediaPipe / segmentation extras
    ├── requirements-classifier.txt optional local CLIP (tokenizers)
    ├── requirements-detection.txt pinned ONNX Runtime for local YOLOX-Nano detection
    ├── alembic/            versioned schema migrations (0001 through 0011)
    ├── scripts/            query, redo, sheet plan, ingest, knowledge, CV, and
    │                       persistence check scripts + fixtures/
    └── app/
        ├── knowledge/      film craft reference JSON data and loader
        ├── routes/         qa.py, sessions.py, projects.py, batches.py,
        │                   query_sessions.py, query_runs.py, query_redo.py
        ├── schemas/        qa_schema.py, chat_schema.py, project_schema.py,
        │                   batch_schema.py, detection_schema.py,
        │                   query_session_schema.py, query_run_schema.py,
        │                   query_redo_schema.py
        ├── services/       database.py, sessions.py, projects.py, documents.py,
        │                   project_chat.py, chat.py, vision.py, cache.py,
        │                   batches.py, batch_processing.py, batch_chat.py,
        │                   detection_evidence.py, document_intelligence.py,
        │                   queue.py, stores.py, uploads.py, prompt_builder.py,
        │                   query_sessions.py, query_runs.py, query_redo.py,
        │                   query_plan.py,
        │                   ingest/ (classifier, builder),
        │                   matching/ (master_sort),
        │                   cv/ (engine, preprocess, device, registry, detector,
        │                   taxonomy, classifier, asset_role, spatial, modules),
        │                   prompt_engine/
        └── prompts/        qa_instructions.txt, chat_instructions.txt,
                            project_chat_instructions.txt
```
