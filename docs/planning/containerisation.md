# IMG QA Containerisation Specification

**Document:** `containerisation.md`  
**Project:** IMG QA (Image Query Assistant)  
**Purpose:** Detailed implementation brief for the coding agent.

## 1. Objective

Containerise the existing IMG QA application with Docker Compose. The stack must include:

1. React + Vite frontend
2. Python + FastAPI backend
3. PostgreSQL database with the `pgvector` extension enabled
4. Redis cache service

The result must start with:

```powershell
docker compose up --build
```

This is an infrastructure and persistence task, not a product rewrite. Preserve the existing Workflow, Dashboard, Session Detail, Conversation Studio, image upload, chat, and QA/report behaviour.

## 2. Current project context

Project location on Windows:

```text
C:\Users\Sriharsha\Clients\fastpace\img-qa
```

Expected structure, to be verified before editing:

```text
img-qa/
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── routes/
│   │   ├── schemas/
│   │   └── services/
│   └── ...
└── frontend/
    ├── src/
    ├── package.json
    └── ...
```

Current stack:
- Frontend: React + Vite
- Backend: Python + FastAPI + Uvicorn
- AI provider: Gemini multimodal API
- Current persistence: SQLite
- Uploaded asset storage: filesystem
- Planned database: PostgreSQL + pgvector
- Cache: Redis

The expected FastAPI import path is `app.main:app`, launched from the `backend/` directory. Verify this in the repository. Do not assume `main:app`.

A previous Vite proxy error showed requests being sent to `127.0.0.1:8000`. In Docker, `127.0.0.1` inside the frontend container refers to the frontend container itself. Container-to-container calls must use the Compose service hostname, such as `backend`.

## 3. Target architecture

```text
Browser
  |
  | http://localhost:8080
  v
Frontend container (Nginx)
  |
  | /api/* -> http://backend:8000
  v
Backend container (FastAPI)
  |                         |
  v                         v
PostgreSQL                 Redis
(db:5432)                  (redis:6379)
  |
  +-- pgvector extension
```

Compose services:

| Service | Technology | Responsibility |
|---|---|---|
| `frontend` | React/Vite build served by Nginx | Application UI |
| `backend` | FastAPI + Uvicorn | API, sessions, chat, image QA |
| `db` | PostgreSQL with pgvector | Durable relational and future vector data |
| `redis` | Redis | Cache and short-lived data |

All services must share a private Docker Compose network.

Recommended host URLs:
- Application: `http://localhost:8080`
- Backend direct access, for local debugging: `http://localhost:8000`
- Health endpoint: `http://localhost:8000/api/health`
- API docs: `http://localhost:8000/docs`

PostgreSQL and Redis should not be published to the host by default. If local debugging requires port mappings, make them optional and document them.

## 4. Key architecture decisions

### 4.1 pgvector is a PostgreSQL extension

Use a pinned PostgreSQL image that includes pgvector. Do not use an unpinned `latest` tag.

Enable the extension during database initialization or through a versioned migration:

```sql
CREATE EXTENSION IF NOT EXISTS vector;
```

PostgreSQL must support ordinary relational data independently of whether vector search is implemented.

**Scope boundary:** enabling pgvector does not require implementing embeddings, similarity search, RAG, or a vector retrieval pipeline. Those are future features unless the current code already depends on them.

### 4.2 ORM choice

The backend is Python + FastAPI. Prefer a Python-native data layer such as SQLAlchemy.

Before implementing:
1. Inspect the current SQLite store and all database access points.
2. Identify whether an ORM or migration tool already exists.
3. Report the current data-access approach.
4. If no ORM exists, use SQLAlchemy for PostgreSQL unless the project owner explicitly directs otherwise.
5. Use Alembic for versioned schema migrations if SQLAlchemy is adopted and migrations are needed.

Do not introduce Prisma just because it was discussed previously. Prisma is primarily a TypeScript/JavaScript ORM and would require a separate Node.js data layer or a larger architectural change. Do not run competing ORMs against the same application tables.

### 4.3 Redis boundaries

Configure the backend connection using:

```text
redis://redis:6379/0
```

Redis is not the source of truth for sessions, messages, reports, or uploaded assets. PostgreSQL and persistent asset storage remain authoritative.

Do not claim application caching is implemented merely because Redis is running. Identify a safe, real cache use case before adding cache reads/writes. If none exists yet, provision Redis, health-check it, verify backend connectivity, and document that application caching is not yet active.

Never cache user-specific responses under shared keys. Include relevant session/user identity in keys. Do not cache secrets or unredacted credentials.

## 5. Expected repository additions

Adapt to the real repository, but aim for:

```text
img-qa/
├── docker-compose.yml
├── .env
├── .env.example
├── .dockerignore
├── containerisation.md
├── frontend/
│   ├── Dockerfile
│   ├── nginx.conf
│   └── ...
└── backend/
    ├── Dockerfile
    └── ...
```

Use named Docker volumes for PostgreSQL data and any intentional Redis persistence. Use a persistent volume or documented bind mount for backend uploads. Do not keep mutable application data only in a container's writable layer.

Do not restructure source code unnecessarily.

## 6. Backend Dockerfile

Create `backend/Dockerfile`.

Requirements:
- Use a stable, pinned Python base image compatible with the project's current Python version and dependencies.
- Install from the existing dependency file.
- Install only required OS packages.
- Use a non-root runtime user where practical.
- Set an explicit working directory.
- Do not copy `.env`, `.venv`, virtual environments, local databases, caches, or local runtime uploads into the image.
- Run Uvicorn on `0.0.0.0:8000` inside the container.
- Do not use `--reload` in the production Compose configuration.
- Add a health check against the actual health endpoint.

Expected command shape, subject to verifying the actual import path:

```dockerfile
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

## 7. Frontend Dockerfile and Nginx

Create `frontend/Dockerfile` as a multi-stage build:

1. Node build stage installs dependencies and builds the Vite app.
2. Nginx runtime stage serves the static production build.

Requirements:
- Use `npm ci` when a valid lockfile exists.
- Do not silently discard or regenerate the lockfile.
- Use the existing production build script.
- Configure Nginx to proxy `/api/` to `http://backend:8000`.
- Configure SPA fallback so direct navigation and refresh work on `/dashboard`, `/dashboard/:sessionId`, `/studio`, and `/studio/:sessionId`.
- Browser API calls should use relative `/api/...` paths.
- Do not bake secrets into Vite variables or image layers.
- Support multipart uploads and set a reasonable request body-size limit.
- Set a suitable proxy read timeout for longer AI requests.
- Preserve query parameters, headers, methods, and request bodies.

The production frontend must not depend on the Vite development server.

If a separate development Compose override is useful, add it without making the production setup unnecessarily complex. Preserve the existing local development workflow.

## 8. Docker Compose requirements

Create root-level `docker-compose.yml` with `frontend`, `backend`, `db`, and `redis`.

Requirements:
- Private shared network.
- Named persistent PostgreSQL volume.
- Persistent backend asset volume mounted at the actual existing asset path.
- Optional Redis volume only if Redis persistence is intentionally enabled.
- Environment variables supplied through `.env`.
- Health checks for PostgreSQL, Redis, and backend; frontend health check where practical.
- Use health-aware dependencies where supported, but do not treat startup order as a replacement for backend connection retries.
- Appropriate restart policies.
- No secrets hardcoded in Compose.
- No `localhost` hostnames for inter-container communication.
- No public PostgreSQL or Redis port mapping by default.

Example environment template (adapt names to existing application configuration):

```env
APP_ENV=production
LOG_LEVEL=INFO

POSTGRES_DB=imgqa
POSTGRES_USER=imgqa_user
POSTGRES_PASSWORD=replace_with_a_local_secret
DATABASE_URL=postgresql+psycopg://imgqa_user:replace_with_a_local_secret@db:5432/imgqa

REDIS_URL=redis://redis:6379/0

GEMINI_API_KEY=replace_with_your_key
GEMINI_API_BASE=https://generativelanguage.googleapis.com
GEMINI_MODEL=gemini-2.5-flash
GEMINI_TIMEOUT_SECONDS=...

CORS_ORIGINS=http://localhost:8080
```

This is a template, not an instruction to rename current settings blindly. Inspect current settings and preserve compatible names.

Rules:
- Never overwrite the user's existing `.env`.
- `.env` must be ignored by Git.
- `.env.example` contains placeholders only.
- Never prefix server secrets with `VITE_`.
- Database hostname inside Compose is `db`.
- Redis hostname inside Compose is `redis`.
- Validate required settings at startup with useful, non-secret errors.

## 9. SQLite to PostgreSQL migration

The current Dashboard uses SQLite persistence. Do not silently discard existing sessions, messages, reports, or asset metadata.

First inspect:
- SQLite schema and migration/version logic.
- Tables, columns, indexes, foreign keys, and relationships.
- How reports and corrected prompts are stored.
- How asset metadata maps to uploaded files.
- Existing database paths and scripts.

Implement a safe migration path that:
- Leaves the original SQLite database untouched.
- Detects whether migration has already completed or is safe to repeat.
- Preserves session IDs.
- Preserves message order and timestamps.
- Preserves reports and corrected prompts.
- Preserves asset IDs and metadata.
- Preserves relationships and cascade-delete behaviour.
- Reports source and target row counts and any failures.
- Does not log secrets or image contents.

Do not delete the SQLite database after migration.

### Uploaded files

Image/file bytes currently live on disk. Keep them persistent and ensure asset records still resolve to the correct files.

If current code uses a path such as `backend/.data/sessions`, verify it and mount persistent storage at the corresponding container path. Do not invent a path. Verify upload, read, delete, and session-cascade cleanup.

Do not store image bytes in Redis. Do not move image files into PostgreSQL unless the existing design explicitly requires it.

### Database migrations at startup

Use a controlled migration command or startup process. Do not rely on manual shell commands to create tables. Avoid concurrent migrations from multiple backend replicas.

The backend must retry database connections while the database becomes ready, or fail with a clear diagnostic.

Do not replace an existing migration system with `create_all()`.

## 10. Health checks and operational behaviour

Verify:

| Component | Required check |
|---|---|
| Frontend | HTTP response from `/` |
| Backend | Existing `/api/health` endpoint |
| PostgreSQL | `pg_isready` |
| pgvector | Extension exists in PostgreSQL |
| Redis | `redis-cli ping` returns `PONG` |

Where practical, backend health should distinguish:
- API process alive.
- Database connection healthy.
- Redis connection healthy.
- AI provider configuration present.

Do not report the AI provider as reachable merely because an API key exists. Configuration and live provider connectivity are different checks.

## 11. Security and Docker ignore rules

Create or update `.dockerignore` and `.gitignore` carefully.

Exclude as appropriate:
- `.env` and secret files
- `.venv`, `venv`
- `node_modules`
- `__pycache__`
- `.pytest_cache`
- local SQLite database files
- runtime uploads and logs
- frontend build output when not needed as build input

Do not copy the host's Python virtual environment or `node_modules` into images.

Use non-root runtime users where practical. Keep PostgreSQL and Redis internal. Keep Gemini credentials exclusively in the backend runtime environment. Do not bake secrets into image layers or build arguments. Do not print credentials in logs.

## 12. Required implementation milestones

Work incrementally. Audit before editing and preserve uncommitted work.

### Milestone A: Repository audit

Inspect and report:
- Backend entry point and dependency file.
- Frontend scripts and lockfile.
- Vite proxy configuration.
- Existing environment variable names.
- SQLite implementation and schema.
- Upload storage paths.
- Health endpoint.
- Tests and scripts.
- Git status and uncommitted changes.

Do not overwrite user changes or `.env`.

### Milestone B: Backend container

- Add backend Dockerfile.
- Build the image.
- Run the correct FastAPI import path on `0.0.0.0:8000`.
- Verify `/api/health`.
- Check logs for import/configuration errors.

### Milestone C: PostgreSQL and pgvector

- Add PostgreSQL with pgvector.
- Add persistent volume.
- Enable and verify `vector` extension.
- Add versioned schema migrations.
- Implement/test SQLite-to-PostgreSQL migration.
- Verify session, message, report, and asset metadata.

### Milestone D: Redis

- Add Redis and health check.
- Configure backend URL.
- Verify backend connectivity and `PING`/`PONG`.
- Document whether application caching is actually used.

### Milestone E: Frontend container

- Add multi-stage frontend Dockerfile.
- Add Nginx config.
- Proxy `/api/` to `backend:8000`.
- Add SPA fallback.
- Verify direct route navigation and refresh.

### Milestone F: Full Compose integration

- Start all services with `docker compose up --build`.
- Verify service health and network connectivity.
- Verify database and asset volumes survive container recreation.
- Test the existing application workflows.

### Milestone G: Documentation

Update README with prerequisites, environment setup, start/stop commands, logs, migration, backup/restore, troubleshooting, and non-Docker development instructions.

Keep this specification as the detailed implementation brief.

## 13. Commands to document and verify

Start in foreground:

```powershell
docker compose up --build
```

Start detached:

```powershell
docker compose up --build -d
```

Check services:

```powershell
docker compose ps
```

View all logs:

```powershell
docker compose logs -f
```

View individual service logs:

```powershell
docker compose logs -f backend
docker compose logs -f frontend
docker compose logs -f db
docker compose logs -f redis
```

Stop services while preserving volumes:

```powershell
docker compose down
```

Rebuild one service:

```powershell
docker compose up --build -d backend
```

Check Redis:

```powershell
docker compose exec redis redis-cli ping
```

Expected:

```text
PONG
```

Check pgvector:

```sql
SELECT extname FROM pg_extension WHERE extname = 'vector';
```

**Destructive command warning:**

```powershell
docker compose down -v
```

This removes named volumes, including PostgreSQL data and any other data stored in named volumes. Never use it as routine cleanup or during migration. Explain the consequences and obtain approval before running it.

## 14. Acceptance criteria

### Containers and networking

- [ ] `docker compose config` succeeds.
- [ ] All four services build and start.
- [ ] Health checks pass.
- [ ] Frontend reaches backend through the Compose network.
- [ ] Backend reaches PostgreSQL via `db`.
- [ ] Backend reaches Redis via `redis`.
- [ ] No container uses another container's `localhost`.
- [ ] PostgreSQL and Redis are not unintentionally exposed.

### Database and persistence

- [ ] PostgreSQL uses a persistent named volume.
- [ ] pgvector extension is enabled and verified.
- [ ] Schema migrations complete successfully.
- [ ] SQLite migration preserves existing data and source SQLite remains untouched.
- [ ] Session IDs, message order, reports, corrected prompts, and asset metadata are preserved.
- [ ] Uploaded files remain available after backend container recreation.
- [ ] Data remains after `docker compose down` followed by `docker compose up`.
- [ ] Cascade deletion still works.

### Application behaviour

- [ ] `http://localhost:8080` loads.
- [ ] `/dashboard` loads directly and survives refresh.
- [ ] `/dashboard/{sessionId}` loads directly and survives refresh.
- [ ] `/studio` loads.
- [ ] `/studio/{sessionId}` loads directly and survives refresh.
- [ ] Workflow navigation works.
- [ ] Dashboard lists existing sessions.
- [ ] Session detail shows correct messages, assets, and reports.
- [ ] Continue Session opens the correct Studio session.
- [ ] Image upload and retrieval work.
- [ ] Chat messages persist.
- [ ] A real QA analysis completes and its report persists.
- [ ] Report and corrected prompt remain available after restart.

### Security and documentation

- [ ] No secrets are committed or baked into images.
- [ ] `.env.example` contains placeholders only.
- [ ] `.env` is Git-ignored.
- [ ] Docker ignore rules exclude local development artefacts.
- [ ] Logs do not reveal secrets.
- [ ] README explains safe operation and data preservation.

## 15. Explicit non-goals

Do not implement unless separately requested:
- Redesign the UI.
- Rewrite FastAPI in Node.js.
- Add Prisma or a separate Node data service.
- Implement vector embeddings or semantic search.
- Implement RAG.
- Change Gemini or the QA evaluation logic.
- Change API contracts unnecessarily.
- Add Celery, RabbitMQ, Kafka, or another queue.
- Add Kubernetes.
- Add cloud deployment infrastructure.
- Add authentication or multi-tenancy.
- Delete or overwrite the SQLite database.
- Remove existing local development support.

## 16. Agent working rules

1. Inspect the repository before editing. Actual code is the source of truth.
2. Check `git status` and preserve uncommitted user work.
3. Never overwrite `.env`.
4. Verify paths, endpoint names, settings, and schema fields. Do not invent them.
5. Do not silently change API contracts.
6. Do not remove tests to make a build pass.
7. Do not claim a test passed unless it was run. Report command and result.
8. Distinguish mocked tests from tests using the real Gemini API.
9. Do not run destructive database or volume commands without explicit approval.
10. Keep changes incremental and commit completed milestones if that is the repository's existing workflow.
11. If a decision materially changes the architecture, stop and explain the trade-off before proceeding.
12. If migration fails, preserve the source database and report the failure. Do not attempt destructive recovery automatically.

## 17. Final agent handover report

At completion, report:
1. Final service architecture.
2. Files created and modified.
3. Docker base images and pinned versions.
4. Host and internal ports.
5. Required environment variables.
6. Migration approach and source/target row counts.
7. Volume names and mount paths.
8. Commands to start, stop, rebuild, and inspect logs.
9. Acceptance tests actually run and their results.
10. Known limitations and unfinished work.
11. Whether Redis is only provisioned or used by application caching.
12. Whether pgvector is only enabled or used by application features.

**Definition of done:** A developer can configure `.env`, run `docker compose up --build`, open `http://localhost:8080`, and use the existing IMG QA workflows with durable PostgreSQL and uploaded-file persistence. Recreating containers must not erase application data.
