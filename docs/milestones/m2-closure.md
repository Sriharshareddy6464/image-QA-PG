# M2 Closure and M3 Readiness

Date: 2026-12-20
Repository: `img-qa`
Scope: closure verification for Milestone M2 (two-layer asset-role and visual-content classification), followed by M3 planning authorization.

Commit trail reviewed for this closure:

| Commit | Purpose |
| --- | --- |
| `a1ae9bd` | M0 visual-intelligence audit |
| `3e6bf00` | M1 CV foundation (registry, device, preprocessing) |
| `428879d` | M2 two-layer asset-role and visual-content classification |
| `d33e601` | Alembic URL override fix and PostgreSQL mode for project regression script (closure harness fix) |

Working tree was clean at the start of closure (`git status --short` returned no output) and the M2 commit `428879d` is the reviewed baseline. The harness fix `d33e601` was committed separately before this document; this document is committed separately as requested. Nothing was pushed.

Environment used for all checks: Docker Compose services `imgqa-backend-1`, `imgqa-db-1`, `imgqa-redis-1`, `imgqa-frontend-1`; backend on PostgreSQL (`db:5432`, database `imgqa`) via the entrypoint-derived `postgresql+psycopg` URL; Redis healthy; frontend served by Nginx on port 8080.

---

## 1. Committed M2 diff review

Commands:

```bash
git status --short
git log --oneline -4
git show --stat --oneline 428879d
```

Review result:

- `428879d` changes 26 files: `+2353 -26`.
- M2 adds two independent sections to evidence:
  - `asset_role` (`backend/app/services/cv/asset_role.py`) derived **only from upload/project context metadata**. It never reads pixels (`visual_inference: false`, provenance `uses_image_pixels: false`) and maps Query roles, Batch upload kinds and Project documents to `character_reference`, `environment_reference`, `mastershot`, `production_shot`, `document`, `other` or `unknown`.
  - `classification` (`backend/app/services/cv/classifier.py`) derived **only from pixel content** using a local quantized CLIP model with a deterministic OpenCV-only fallback. It reports visual characteristics and never outputs application roles or character identities.
- Evidence preserves existing CV keys (`status`, `engine`, `image`, `preprocessing`, `quality`, `colors`, `asset_role`, `detections`, `spatial`, `classification`, `segmentation`, `ocr`, `landmarks`, `depth`, `duration_ms`, `cache_ttl_seconds`), Query/Project/Batch routes, and the legacy seven-module health map (`opencv`, `yolo`, `segmentation`, `classification`, `ocr`, `mediapipe`, `depth`).
- Query/HTTP integration was verified to keep the two layers independent: the same image uploaded as `generated` and as a `character` reference gets different `asset_role.role` values (`production_shot` vs `character_reference`) with identical `classification` output.
- Model files, downloader, benchmark, evaluation doc, fixtures and check script are all present; model artifacts are excluded from git via `.gitignore` and stored under `.data/models`.
- During closure testing, one unrelated harness/environment bug was found in the Alembic migration URL handling (see section 5) and fixed in `d33e601`. No M2 classifier logic defect was found in the reviewed diff.

---

## 2. CLIP score semantics and how the 0.65 threshold is applied

Implementation: `backend/app/services/cv/classifier.py` (`_image_embedding`, `_prompt_embeddings`, `_model_result`); threshold config: `backend/app/config.py` (`CV_CLASSIFICATION_MIN_CONFIDENCE`, default `0.65`, clamped to `[0.5, 0.99]`).

### Image embedding

1. Convert decoded BGR image to RGB.
2. Scale the shortest edge to `224` (bicubic), keeping aspect ratio; center-crop `224 x 224`.
3. Scale pixels to `[0, 1]`, normalize with CLIP mean `(0.48145466, 0.4578275, 0.40821073)` and std `(0.26862954, 0.26130258, 0.27577711)`, and send a `[1, 3, 224, 224]` float32 tensor to `vision_model_quantized.onnx` on `CPUExecutionProvider`.
4. L2-normalize the output embedding (`512` dimensions). `verified=True` is recorded after the model completes inference.

### Prompt embeddings

For each of the 7 groups, each label has a fixed phrase list. Every phrase is expanded through 3 templates (`"{}"`, `"a photo of {}"`, `"a picture of {}"`), tokenized and padded/truncated to `77` tokens, then passed through `text_model_quantized.onnx`. Each prompt vector is L2-normalized; the vectors for one label are averaged and the mean is L2-normalized again to produce that label's prompt embedding. Prompt embeddings are computed once at model load for `CV_CLASSIFICATION_PROMPT_VERSION=v1`.

### Scoring and threshold application

For each group (each group is a binary pair of labels):

```text
similarity[label]  = dot(image_embedding, prompt_embedding[label])      # cosine similarity, in [-1, 1]
logit[label]       = similarity[label] * 100.0                          # LOGIT_SCALE = 100.0
probability[label] = softmax(logits over the two labels in this group)
```

- The top label in each group is the label with the larger probability.
- `confidence` in evidence is that top probability, rounded to 3 decimals for display; the uncertainty comparison uses the unrounded probability.
- `uncertain = top_confidence < CV_CLASSIFICATION_MIN_CONFIDENCE` (default `0.65`).
- Labels with `uncertain == false` are placed in `confident_labels`; the rest stay in `uncertain_labels`. Every group still reports its label, confidence, uncertainty flag and both label scores, so uncertain cases remain inspectable.
- Groups are scored **independently**; there is no cross-group softmax or joint image-level probability. An image can be `outdoor_scene` + `architecture` + `photograph` + `daytime` at once.
- The threshold is applied **per group to the top label's binary softmax confidence**, not to a global ranking or an external absolute similarity cutoff.

Interpretation and caveat:

- With `LOGIT_SCALE = 100`, the default `0.65` cutoff corresponds to a two-label logit gap of `ln(0.65 / 0.35) ≈ 0.619`, i.e. a raw cosine-similarity gap of only about `0.0062` between the winning and losing candidate phrase set. This makes the confidence a **prompt-relative ranking score, not a calibrated probability**. Borderline scores near 0.65 can flip with small image variation; the visible `0.65` boundary should not be read as an accuracy guarantee.
- Because prompts and quantization affect the score distribution, the threshold is tied to `CV_CLASSIFICATION_PROMPT_VERSION`, `CV_CLASSIFICATION_MODEL_ID` and the pinned model files. Changing any of them requires re-running calibration on the broader validation set described in section 7.
- The actual threshold value used is recorded in evidence at `classification.thresholds.min_confidence`; changing the environment variable takes effect on the next backend process start.

### Person handling and fallback semantics

- CLIP's `people` group contributes only `person_present` / `person_absent` presence and confidence. It never identifies characters.
- `classification.person.count` is populated only from the YOLO detector when `detections.status == "ok"` and a `person` count is present (`count_source: "yolo"`). Otherwise `count` is `null` with an explicit count status/source. If CLIP presence is `unknown`/`uncertain` but a YOLO count exists, presence is resolved from the count with `presence_source: "yolo_count"`.
- When model packages/files are missing or inference fails, `classification.status` is `partial` with `method: "opencv_heuristics"`: only deterministic measurements plus forced-uncertain day/style hints are returned, all confident labels are empty, and the rest of the analysis pipeline continues. `asset_role` is unaffected.

---

## 3. Model provenance, checksums, runtime versions and reproducible installation

### Pinned model artifacts

Source repository: `https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/main`
Base model: `openai/clip-vit-base-patch32`
License: MIT
Model ID in evidence: `clip-vit-base-patch32-int8`
Quantization: int8 ONNX split vision/text towers, CPU execution

| Artifact | Size (bytes) | SHA-256 |
| --- | ---: | --- |
| `vision_model_quantized.onnx` | 89,117,001 | `583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299` |
| `text_model_quantized.onnx` | 64,504,507 | `73baab855d406190da9faa498cfedf65f15cf309f4cc7385b7b032e6d08e5c3a` |
| `tokenizer.json` | 2,224,119 | `f7f3b7af117d467b58374797691a6438d3e6b9e9cef800dfd5dced7f697a90cd` |
| `config.json` | 4,524 | `493ef57ff783e42d1530c91b53469b7fdf8db8a9c1408e86998fcb7899a4f495` |
| `preprocessor_config.json` | 520 | `6f638fb9401a6d6296feff533ee7efe657b787c49f954f82f5906b36ef2a1b1f` |

`backend/scripts/download_classifier_model.py` pins these URLs, sizes and SHA-256 hashes, downloads atomically via `.part` files into the classifier directory, and verifies size and digest before accepting each file. Inference performs no network access.

### Observed runtime versions (after container recreation and restore)

Command:

```bash
docker compose exec -T backend python -c "import sys, cv2, onnxruntime, tokenizers, importlib.util; print('python', sys.version.split()[0]); print('onnxruntime', onnxruntime.__version__); print('tokenizers', tokenizers.__version__); print('opencv', cv2.__version__); print('torch', importlib.util.find_spec('torch') is not None); print('ultralytics', importlib.util.find_spec('ultralytics') is not None)"
```

Result:

```text
python 3.11.9
onnxruntime 1.20.1
tokenizers 0.21.4
opencv 4.10.0
torch False
ultralytics False
```

- Backend base image: `python:3.11.9-slim-bookworm`.
- Device: CPU (no torch/CUDA runtime present); evidence records `device: "cpu"`.
- Optional requirements file `backend/requirements-classifier.txt` pins `onnxruntime>=1.19,<1.21` and `tokenizers>=0.20,<0.22`; classifier runtime imports are `onnxruntime` and `tokenizers`.
- `ultralytics` is intentionally not installed, so YOLO object detection reports `unavailable` and the CV foundation detection threshold check is skipped (see section 6).

### Reproducible installation procedure

Standard path (requires outbound access to PyPI during setup, then model download once):

```bash
cd /c/Users/Sriharsha/Clients/fastpace/img-qa
docker compose build backend
docker compose up -d --wait backend
docker compose exec -T backend python -m pip install -r requirements-classifier.txt
docker compose restart backend
docker compose up -d --wait backend
docker compose exec -T backend python scripts/download_classifier_model.py
docker compose exec -T backend python -c "from app.services.cv import classifier; print('deps', classifier.dependencies_available(), 'files', classifier.model_files_present(), 'dir', classifier.model_dir())"
```

`backend/requirements-classifier.txt` content:

```text
onnxruntime>=1.19,<1.21
tokenizers>=0.20,<0.22
```

The model directory defaults to `CV_MODEL_DIR=/app/.data/models` and `CV_CLASSIFIER_DIR=/app/.data/models/clip`. The backend container bind-mounts host `./backend/.data` to `/app/.data`, and `.data/` is gitignored.

### Observed installation limitation and offline fallback used in this environment

- Online `pip install -r requirements-classifier.txt` inside the container failed twice with PyPI `ReadTimeoutError` (slow `onnxruntime` and `sympy` downloads), so retrying was stopped.
- To complete verification without changing repository requirements, wheels were downloaded on the host for Linux x86_64 CPython 3.11:

```bash
python -m pip download --only-binary=:all: \
  --platform manylinux_2_28_x86_64 --platform manylinux_2_17_x86_64 \
  --platform manylinux2014_x86_64 --platform any \
  --python-version 311 --implementation cp --abi cp311 \
  -r backend/requirements-classifier.txt -d /tmp/imgqa-wheels
docker compose cp /tmp/imgqa-wheels backend:/tmp/imgqa-wheels
MSYS_NO_PATHCONV=1 docker compose exec -T backend \
  python -m pip install --no-index --find-links /tmp/imgqa-wheels onnxruntime==1.20.1
MSYS_NO_PATHCONV=1 docker compose exec -T backend \
  python -m pip install --no-index --no-deps --find-links /tmp/imgqa-wheels tokenizers==0.21.4
docker compose restart backend
docker compose up -d --wait backend
```

Note on exact fallback state: `onnxruntime==1.20.1` was installed with its dependencies from the wheelhouse, while `tokenizers==0.21.4` was installed with `--no-deps` because the local tokenizer path (`Tokenizer.from_file`) does not need `huggingface_hub`/`hf-xet`. A normal online `pip install -r requirements-classifier.txt` installs the full transitive set. The runtime imports and inference were verified in the resulting container (`Classifier environment: model=ready (deps=True, files=True)`).

### Verification of pinned files

```bash
docker compose exec -T backend python scripts/download_classifier_model.py
```

Output after recreation/restore:

```text
OK    vision_model_quantized.onnx — already verified
OK    text_model_quantized.onnx — already verified
OK    tokenizer.json — already verified
OK    config.json — already verified
OK    preprocessor_config.json — already verified

Classifier artifacts ready in /app/.data/models/clip
```

---

## 4. Model artifact persistence across container recreation

The intended persistence path is the backend bind mount `./backend/.data -> /app/.data`; model files live at `/app/.data/models/clip`. `docker inspect imgqa-backend-1` confirmed the bind source is `C:\Users\Sriharsha\Clients\fastpace\img-qa\backend\.data`, destination `/app/.data`, read-write.

Procedure executed:

```bash
docker compose up -d --force-recreate --wait backend
```

Results:

- Before recreation, SHA-256 and byte sizes of all five model files on the host/public path matched the pinned values in section 3.
- After recreation, all five files inside the container at `/app/.data/models/clip` had the same byte sizes and identical SHA-256 values, and `download_classifier_model.py` reported all five as `already verified`.
- Expected container-local behavior was also observed: recreating the container removed runtime-installed Python packages (`onnxruntime` and `tokenizers` were no longer importable), so `/api/health` reported classification `unavailable` with `missing package(s): onnxruntime, tokenizers`. Model files were not lost.
- After the package restore and backend restart described in section 3, health reported:

```text
{'status': 'ready', 'availability': True, 'verified': True, 'model': 'clip-vit-base-patch32-int8', 'version': '1.20.1', 'artifact': '/app/.data/models/clip/vision_model_quantized.onnx'}
db_ok True redis_ok True
```

Conclusion: **model artifacts survive container recreation through the persistent `.data/models/clip` bind mount**. Optional Python runtime packages are container-layer state and do **not** survive recreation; setup must reinstall `requirements-classifier.txt` (or the image must be rebuilt with them) after recreate before classification becomes `ready` again.

---

## 5. Project regression on PostgreSQL and separate SQLite investigation

### Supported PostgreSQL configuration

Commands and checks:

```bash
docker compose run --rm --no-deps -T backend python scripts/check_projects.py --postgres
```

- Result: **all 18 checks passed**.
- The script creates a temporary project, exercises document validation/extraction/storage/round-trip and cleans up in a `finally` block; in `--postgres` mode it reads a baseline list count and verifies total increases by exactly one.
- PostgreSQL row counts before and after the run were unchanged: `projects=1`, `project_files=2`, `project_messages=4` (no test rows left behind).

Live HTTP smoke against the running backend (PID1 on PostgreSQL) also passed:

- `/api/health`: 200, `database_ok: true`.
- `POST /api/projects`: 201 (test project `7ca293b4a427`).
- Screenplay upload: 201, file status `ready`.
- File list: 200; original file download: 200 with matching bytes.
- Project detail: 200; project list: 200; delete: 204; subsequent detail: 404.
- PostgreSQL counts remained unchanged at `1 / 2 / 4` after cleanup.

`docker compose exec` nuance: the main backend process (PID1) receives the entrypoint-derived PostgreSQL `DATABASE_URL`; a one-off `docker compose exec ... python` shell does not inherit that runtime export and falls back to local SQLite unless `DATABASE_URL` is supplied explicitly. Use `docker compose run --rm --no-deps -T backend ...` (which goes through the entrypoint) or export `DATABASE_URL` for one-off PostgreSQL scripts.

### SQLite `projects` table failure investigated separately

- Symptom: isolated temporary SQLite runs of `check_projects.py` failed with `sqlite3.OperationalError: no such table: projects`.
- Root cause: `backend/alembic/env.py` unconditionally executed
  `config.set_main_option("sqlalchemy.url", DATABASE_URL...)`, overwriting the URL that `database.ensure_schema(url)` had configured for the temporary SQLite database. Migrations therefore ran against the default/global database instead of the temp file, leaving the temp database with no `projects` table.
- Fix in `d33e601`: only set `sqlalchemy.url` from the global `DATABASE_URL` when the Alembic config does not already specify a URL.

```python
config = context.config
if not config.get_main_option("sqlalchemy.url"):
    config.set_main_option("sqlalchemy.url", DATABASE_URL.replace("%", "%%"))
```

- Post-fix verification: isolated SQLite run passed all 18 checks:

```bash
backend/.venv/Scripts/python.exe backend/scripts/check_projects.py
```

- The SQLite database file was not deleted, and the production PostgreSQL path remains unchanged.

---

## 6. Regression results (Query, Batch, CV foundation, classification, frontend)

### CV foundation

Command:

```bash
docker compose exec -T backend sh -c 'export PYTHONPATH=/app && python scripts/check_cv_foundation.py --base-url http://127.0.0.1:8000'
```

Result: **all checks passed; 1 skip(s), 0 failure(s)**.

- Skip: `detection threshold — detection status=unavailable` (YOLO/ultralytics is optional and not installed in this container).
- Health modules: `{opencv: ready, yolo: unavailable, segmentation: disabled, classification: ready, ocr: unavailable, mediapipe: unavailable, depth: disabled}`.
- Legacy seven-module contract and CV capabilities/status contract preserved.
- Environment caveat: running this script via `docker compose exec -T backend python scripts/check_cv_foundation.py` alone failed with `ModuleNotFoundError: No module named 'app'`; exporting `PYTHONPATH=/app` fixed it (script is intended for repo/`PYTHONPATH` execution).

### Local visual-content classification

Command:

```bash
docker compose exec -T backend sh -c 'export PYTHONPATH=/app && python scripts/check_classification.py --base-url http://127.0.0.1:8000'
```

Result: **all checks passed; 0 skip(s), 0 failure(s)**; environment reported `model=ready (deps=True, files=True)`; this exercised the **real local CLIP ONNX model**, not a mock, with no external API call.

Observed fixture predictions (threshold 0.65) included:

- Living room: `indoor_scene 0.986`, `photograph 0.803`, `no_landscape 0.968`, `not_document 0.753`, `person_absent 0.762`; time of day uncertain.
- Taj Mahal: `architecture 0.967`, `photograph 0.858`, `daytime 0.664`, `person_absent 0.741`.
- Matterhorn: `outdoor_scene 0.900`, `landscape 0.991`, `photograph 0.958`, `daytime 0.657`, `person_absent 0.747`.
- Night château: `outdoor_scene 0.766`, `architecture 0.917`, `photograph 0.902`, `nighttime 0.903`, `person_absent 0.696`; landscape uncertain.
- Portrait: `person_present 0.941`.
- Painting: `illustration 0.893`, `landscape 0.960`, `outdoor_scene 0.732`, `person_absent 0.783`.
- Document: `document 0.964`, `photograph 0.861`, `no_landscape 0.982`, `no_architecture 0.760`; people uncertain.
- HTTP role-separation check passed: same image uploaded as `production_shot` vs `character_reference` changed `asset_role` while the classification labels stayed identical.
- Health after first inference: classification `ready` / `verified: true`.

### Query session checks (`check_cv.py`)

Command:

```bash
docker compose exec -T backend python scripts/check_cv.py --base-url http://127.0.0.1:8000
```

Result: **all checks passed**, with **1 skip**:

```text
PASS  health reports the CV engine — {'opencv': 'ready', 'yolo': 'unavailable', 'segmentation': 'disabled', 'classification': 'ready', 'ocr': 'unavailable', 'mediapipe': 'unavailable', 'depth': 'disabled'}
...
SKIP  model reply — API key configured, pass --chat to call it
```

- Covered session creation, upload (`generated`), automatic analysis reaching ready, OpenCV evidence, quality/palette, explicit unavailable modules, manual re-analysis queue + ready, single-asset analysis endpoint, and session deletion.
- Skip reason: the real external model reply path was intentionally not invoked (`--chat` not passed); a visual API key is configured, so the script skips rather than spending a paid external call. Local CV evidence claims are verified; model-reply quality was not exercised in this closure run.
- Test session was deleted by the script.

### Batch session checks (`check_batch.py`)

Command:

```bash
docker compose exec -T backend python scripts/check_batch.py --base-url http://127.0.0.1:8000
```

Result: **all checks passed; all 8 jobs reached `ready`; 0 failed jobs; 2 scenes resolved; scene links and six-section prompt verified; batch chat returned a prompt** (`01. INSTRUCTION` present). No skips.

- Covered batch creation, structured script/descriptions/workbook/reference/mastershot uploads, processing queue, scene resolution, character/environment/shot linking, prompt generation, six-section prompt completeness and batch chat.
- The batch chat check exercises the local `generate_batch_prompt` path (prompt engine), not a paid external multimodal call. Test batch was deleted by the script's `finally` cleanup.

### Frontend regression

Commands / checks:

- Build: `cd frontend && npm run build` — passed (Vite 6.4.6, 53 modules transformed; JS bundle `dist/assets/index-C6zSsWrZ.js` 277.14 kB, CSS `dist/assets/index-BjCRNK7v.css` 27.50 kB).
- Live HTTP through the running Nginx frontend: `/` returned 200, the built JS asset returned 200 (277,142 bytes), and `/api/health` through the frontend returned 200.
- Browser smoke via browser automation: Workflow home page and Studio page loaded; the Visual Analysis panel showed asset role / visual content facts and the local-CV copy (never identifies characters; YOLO optional), with the frontend served bundle matching the build output asset name.
- Limitation: this closure run verified build + live HTTP + page load/snapshots, not a full interactive click/upload/analysis flow in the browser. Full browser interaction remains a follow-up check for M3 UI work.

---

## 7. Follow-up validation plan for broader real-world fixtures (planned, not yet executed)

The 7 repository fixtures are a **curated golden/smoke set** used to confirm wiring, labels and display behavior. They are not a representative sample: no general accuracy claim is made from them, and borderline confidences (e.g. `daytime` 0.657/0.664, document classified `photograph` by style) show calibration/domain limits. The following plan is a prerequisite before publishing accuracy numbers or retuning the 0.65 threshold.

### Dataset design

- Build an independent, larger fixture corpus (target minimum ~400-600 images) covering both ordinary and hard cases, with at least ~30-50 images per group stratum where possible.
- Cover strata across the 7 groups:
  - Settings/style: interior rooms, exterior scenes, urban, natural, synthetic/rendered, screenshots.
  - Architecture/landscape/no-architecture/no-landscape: buildings, monuments, bridges, street scenes, mountains, lakes, forests, mixed scenes, abstract/non-scene images.
  - Style: real photographs, digital illustrations, paintings, cartoons, 3D/CGI renders, scanned pages, UI/document renders.
  - Time of day: bright daylight, overcast, golden hour, night exteriors with lights, dark interiors, mixed/ambiguous lighting.
  - People: no people, single portrait, small distant people, groups/crowds, occluded people, reflections/posters.
  - Document: text pages, forms, tables, slides, screenshots, mockups, low-resolution/blurred text.
  - Robustness: different aspect ratios, resolution extremes, rotation/EXIF orientation, blur, compression artifacts, watermarks, color casts.
  - Forbidden behaviours: images with characters/celebrities/logos where no identity or production-role inference may appear.
- Licensing/provenance: use CC0/public-domain/CC-BY or internally owned/permissioned images; record source URL, author, license, acquisition date and SHA-256 for every file in a manifest. No scraped/unlicensed imagery. Deduplicate and reject near-duplicates/memorized train-like variants.
- Split into calibration/development and blind held-out sets (e.g. 40/60) with source- and near-duplicate-group separation, so the 0.65 threshold and prompts are selected only on calibration data and evaluated once on held-out data. Keep the existing 7 fixtures as a regression smoke set, not held-out evidence.

### Annotation protocol

- Two annotators label each group independently with allowed / disallowed / not-applicable / genuinely-ambiguous; disagreements are adjudicated by a third reviewer. Record labeler agreement as a quality check.
- Freeze the held-out manifest and labels before running the benchmark; do not inspect held-out errors while tuning threshold/prompts.
- Include an `abstain`/`uncertain` ground-truth category for truly mixed cases so abstention is measured instead of forced into a wrong label.

### Metrics and acceptance reporting

- Per group and overall: coverage (fraction confidently labelled at threshold), selective accuracy on covered items, per-label precision/recall, macro-F1, confusion pairs and forbidden-label rate.
- Confidence quality: reliability/calibration curve, expected calibration error (ECE), Brier score, and threshold-sensitivity sweep (report the trade-off; do not report only one threshold).
- Performance slices: brightness/day-night, style/domain, resolution/aspect ratio, object scale, occluded people, document vs photo, source provenance.
- Report raw per-slice numbers with confidence intervals and fixed sample counts; include explicit failure taxonomy and representative failure examples.
- Preserve reproducibility: pin fixture manifest hashes, model/checksum, runtime versions, prompt version and configuration in the report; add a script/command that reruns the benchmark deterministically.
- Gate: publish general-accuracy metrics only after held-out evaluation; any threshold/prompt/model change requires rerunning the frozen evaluation and obtaining review sign-off. Until then, documentation/UI must describe the 7 fixtures as smoke coverage only.

---

## 8. Skips, limitations and follow-up items

- Query model reply check skipped by design (`--chat` would call the configured external API; not invoked in closure). The external model reply path is not re-verified here.
- Batch chat check verified local prompt generation; no external multimodal call was made in that path.
- CV foundation detection threshold check skipped because YOLO optional packages/model are not installed; YOLO health remains `unavailable`. Object detection work is M3 scope.
- OCR/mediapipe remain `unavailable` and segmentation/depth remain `disabled` in this environment; classification degrades to `partial` OpenCV measurements if optional packages/model are absent.
- Optional classifier Python packages are not baked into the image and are lost on container recreation; model files under the bind-mounted `.data/models/clip` persist. Reinstall `requirements-classifier.txt` after recreate or bake dependencies in the image in future provisioning.
- Online PyPI install from the container timed out twice in this environment; closure was completed using offline wheels and `tokenizers --no-deps` (verified imports/inference). PyPI connectivity should be checked for normal fresh installs.
- PostgreSQL project regression was verified through direct store checks plus HTTP CRUD smoke; a full interactive browser project flow was not automated in this closure run.
- Frontend verification covered build, live HTTP and page-load snapshots; full browser interaction (upload/click/analysis) is a manual/follow-up check.
- Broader real-world classification validation (section 7) is only a plan; no general accuracy claim is based on seven fixtures.
- `docker compose exec` does not inherit the entrypoint-exported PostgreSQL `DATABASE_URL`; use `docker compose run` or explicitly pass `DATABASE_URL` for one-off DB tasks.

---

## 9. M3 readiness

All M2 closure checks above are complete, with the skips/limitations listed. M3 planning may proceed from this baseline; the implementation plan is maintained separately in `docs/milestones/m3-implementation-plan.md` and must preserve `asset_role`, `classification`, existing CV evidence keys/contracts, Query/Project/Batch workflows, original-image coordinate traceability, and the rule that person detection is never character identity recognition. M3 does not include M4 segmentation, tracking, embeddings or depth estimation.
