# IMG QA

AI visual production supervisor for generated filmmaking frames.

Given a character reference sheet, environment reference sheet, mastershot, the original
generation prompt and a generated production image, IMG QA reports deviations and produces
a corrected prompt.

**MVP boundary:** IMG QA evaluates and corrects. It never generates or edits images.

## Status

**Milestones 1–4 — complete and live-verified** (frontend, file handling, Gemini
pipeline, QA dashboard).

- Single-screen Studio UI with all five inputs, previews and Analyze button
- Two-stage Gemini analysis: requirements extraction, then evaluation
- Validated QA contract (Pydantic): checks, severity, evidence, correction strategy,
  corrected prompt
- QA report with category summary, prioritized issues, expected vs observed evidence,
  correction strategy and a copy-ready corrected prompt
- Handles loading, validation errors, missing API key, rate limits, transient 429/503
  (one retry) and malformed model output

Live note (Nov 2026): `gemini-2.5-flash` is retired for new API keys and the newest flash
models returned capacity 503s at test time, so the default model is
`gemini-3.1-flash-lite`. If your key reports a model as unavailable, update
`GEMINI_MODEL` — the 404 message names the replacement.

Pending: the 10 known-error test scenarios from the blueprint, using curated
reference/generated image pairs instead of unrelated sample photos.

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

Open http://localhost:5173. Vite proxies `/api` to `http://127.0.0.1:8000`, so both
servers must be running. The header shows `API online · key missing` until
`GEMINI_API_KEY` is set and the backend restarted.

## Configuration

| Variable               | Default                              | Purpose                        |
| ---------------------- | ------------------------------------ | ------------------------------ |
| `GEMINI_API_KEY`       | —                                    | Required for analysis          |
| `GEMINI_MODEL`         | `gemini-3.1-flash-lite`              | Vision model                   |
| `GEMINI_TIMEOUT_SECONDS` | `120`                              | Per-call timeout               |
| `GEMINI_API_BASE`      | `https://generativelanguage.googleapis.com` | Override for proxies/tests |
| `ALLOWED_ORIGINS`      | `http://localhost:5173,...`          | CORS origins                   |

## API

`POST /api/qa/analyze` — `multipart/form-data`

| Field                 | Type   | Notes                        |
| --------------------- | ------ | ---------------------------- |
| character_reference   | image  | JPEG / PNG / WebP, ≤ 10 MB   |
| environment_reference | image  | JPEG / PNG / WebP, ≤ 10 MB   |
| mastershot_reference  | image  | JPEG / PNG / WebP, ≤ 10 MB   |
| generated_image       | image  | JPEG / PNG / WebP, ≤ 10 MB   |
| original_prompt       | string | 10–8000 characters           |

Response:

```json
{
  "status": "needs_revision",
  "summary": "The frame keeps the intended composition ...",
  "score": null,
  "checks": [
    {
      "category": "character",
      "item": "Outfit",
      "status": "failed",
      "severity": "high",
      "expected": "Cream-colored knit skirt and cardigan",
      "observed": "Blue denim outfit",
      "explanation": "Wardrobe contradicts the character reference sheet."
    }
  ],
  "correction_strategy": ["Restore the original cream-colored outfit"],
  "corrected_prompt": "A young female character ..."
}
```

`status` is `needs_revision` when any check is `failed` or `partial`. Checks use
`pass`, `partial`, `failed` or `inconclusive` (hidden/out-of-frame objects are
inconclusive, not failures). `score` stays `null` until a scoring method is established.

Errors return `{ "detail": "..." }`: 400/413/415/422 for input problems, 429 for Gemini
rate limits, 502 for provider failures, 503 when `GEMINI_API_KEY` is missing.

`GET /api/health` → `{ "status": "ok", "ai_configured": true|false }`

## Analysis pipeline

1. **Stage A — extraction:** three reference images + original prompt → checkable
   requirements (Pydantic-validated).
2. **Stage B — evaluation:** generated image + requirements + prompt → per-requirement
   checks, correction strategy and corrected prompt, constrained by a Gemini
   `responseSchema`.
3. Both stages share the master instruction in
   `backend/app/prompts/qa_instructions.txt`.

## Structure

```
img-qa/
├── frontend/          React + Vite + Tailwind
│   └── src/
│       ├── components/  ImageDropzone, ReferenceUploader, PromptInput, OutputUploader,
│       │                QAReport, CorrectedPrompt
│       ├── pages/       Studio.jsx
│       └── services/    qaApi.js
└── backend/           FastAPI
    └── app/
        ├── routes/qa.py
        ├── schemas/qa_schema.py     Pydantic contract + Gemini response schemas
        ├── services/vision.py       Two-stage Gemini orchestration + validation
        ├── services/prompt_builder.py
        └── prompts/qa_instructions.txt
```
