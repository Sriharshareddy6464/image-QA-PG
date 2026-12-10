# Visual Intelligence Audit (M0)

- Project: IMG QA
- Baseline: v0.7, Git HEAD `c34e804`, working tree clean
- Audit date: 2026-12-10
- Scope: map the existing implementation before changing production code.
  Every "verified" statement below comes from reading the code or from the
  live container checks recorded in the README; unexecuted paths are called out.

---

## 1. Existing architecture

| Layer | Implementation |
| --- | --- |
| API | FastAPI app in `backend/app/main.py`; routers `sessions`, `batches`, `projects`, `qa` |
| Sessions | `SessionStore` (SQLAlchemy) + images on disk under `.data/sessions/<session_id>/` |
| Batches | `BatchStore` + files under `.data/batches/`; document and image assets |
| Jobs | `app/services/queue.py`: Redis `BRPOP` worker, `ThreadPoolExecutor` fallback |
| Job execution | `app/services/batch_processing.py` (`execute_job`) for query analysis and batch assets |
| Database | PostgreSQL 17 + pgvector image; SQLAlchemy models; Alembic `0001_initial`, `0002_batch_sessions` |
| Frontend | React 18 + Vite; `AnalysisPanel.jsx` renders query CV evidence |

Visual analysis flow today:

1. Query upload: `POST /api/sessions/{id}/images` stores bytes, inserts an
   `asset_analyses` row (`status=queued`) and a job (`scope=query, stage=analyze`).
2. Batch upload: `POST /api/batches/{id}/assets` does the same with `scope=batch`.
3. Worker: reads the stored bytes and calls `app.services.cv.engine.analyze_image`.
4. Result: `asset_analyses.evidence_json` for query assets; section rows in
   `batch_visual_evidence` for every processed image.
5. Frontend: `AnalysisPanel` polls `/api/sessions/{id}/analyses`.

## 2. Existing CV modules

| Module | File | Status |
| --- | --- | --- |
| Orchestrator | `services/cv/engine.py` | Function `analyze_image()` plus `engine_status()` |
| OpenCV measurements | `services/cv/opencv_analyzer.py` | Working: decode, resize, sharpness (Laplacian variance), brightness, contrast, edge density, orientation, k-means palette |
| Detection | `services/cv/detector.py` | Code present; not executed in the delivered image (ultralytics absent) |
| Segmentation | `services/cv/segmentation.py` | Code present; disabled by config (`SEGMENTATION_ENABLED=false`) |
| OCR | `services/cv/ocr.py` | Tesseract/Paddle wrappers present; not executed (pytesseract absent) |
| Landmarks | `services/cv/landmarks.py` | MediaPipe face/pose present; not executed (mediapipe absent) |
| Depth | `services/cv/depth.py` | Stub; always `disabled`/`unavailable` |
| Spatial | `services/cv/spatial.py` | Runs on detections: centroid, relative position, area ratio, IoU overlaps |

Live health at audit time: `opencv=ready`, `yolo=unavailable`,
`segmentation=disabled`, `ocr=unavailable`, `mediapipe=unavailable`,
`depth=disabled`.

## 3. Actual implemented capabilities (verified)

- Decode JPEG/PNG/WebP bytes, downscale to `CV_IMAGE_MAX_DIMENSION` while
  keeping original width/height and a `scale` factor in `image` metadata.
- Quality measurements and a 4-color palette with hex/RGB/ratio.
- Per-asset analysis lifecycle: queued → processing → ready/failed, persisted
  and re-runnable; evidence rows cleaned on re-run and asset deletion.
- Optional detection output shape: class, class_id, confidence, normalized
  bbox, pixel bbox, counts. Not verified in the delivered image because the
  package is not installed.
- Optional OCR output shape: lines with text/confidence/bbox, joined text.
  Not verified in the delivered image.
- Optional landmark output shape: face/pose counts and simple angles. Not
  verified in the delivered image.
- Spatial summary from detections, including a clearly-labelled IoU-based
  "possible occlusion" hint (bbox-only evidence).

## 4. Installed but unused dependencies

- None in the base image: NumPy and OpenCV are used; document parsers are used
  by batch processing.
- The `tesseract-ocr` system binary **is installed** in the backend image, but
  the `pytesseract` Python package is not, so OCR reports `unavailable`. This is
  a packaging mismatch, not a missing engine capability.
- pgvector extension is available in the database image but no vector column
  or index exists yet.

## 5. Missing dependencies / capabilities

- `ultralytics` (YOLO detection and segmentation), `mediapipe`, `pytesseract`
  are listed in `requirements-cv.txt` but intentionally not installed.
- No classification model, embedding model, tracking algorithm, depth model.
- No model registry, no per-module runtime probe, no versioned model metadata.
- No preprocessing utility: EXIF orientation, format validation and resizing
  are implicit inside OpenCV decode; there is no explicit transform record.
- No processing timeout or confidence configuration (detection/segmentation
  hardcode `conf=0.25`, `imgsz=960`).
- Segmentation returns only per-region area ratios; masks and per-instance
  bounding boxes are discarded.
- No coordinate transform helper from resized analysis space back to original
  pixels (normalized boxes are safe; pixel boxes are in analysis space).
- No visual comparison, identity matching, embeddings, or QA integration.
- No per-module health detail (model, version, device, error reason).

## 6. Existing database support

- `asset_analyses`: `session_id`, `asset_id`, `status`, `evidence_json`,
  `error`, timestamps. One current record per asset; no run history.
- `batch_visual_evidence`: `batch_id`, `scope`, `asset_id`, `processor`,
  `model_name`, `evidence_type`, `coordinates` (text), `confidence`,
  `result_json`, `duration_ms`, `created_at`.
- No dedicated tables for detections, masks, landmarks, runs, or embeddings.
- Binary evidence storage does not exist; only JSON text.
- Alembic migrations are guarded and additive; no destructive steps.

## 7. Existing API support

- `GET /api/health` exposes `computer_vision.{enabled,device,modules}` where
  each module is a plain status string.
- `POST /api/sessions/{id}/images/{asset_id}/analyze` re-runs analysis.
- `GET /api/sessions/{id}/images/{asset_id}/analysis` and
  `GET /api/sessions/{id}/analyses` read stored evidence.
- Batch processing runs through existing batch endpoints; no dedicated CV API.
- No classification/detection/segmentation/geometry/embedding endpoints.

## 8. Existing frontend support

- `AnalysisPanel.jsx`: per-asset status chips, palette swatches, quality flags,
  detection counts (only when detection succeeded), face count, OCR snippet,
  Analyze/Re-run button, 2.5 s polling while jobs are queued/processing.
- Copy correctly states measurements never establish character identity.
- No image overlays, object selection, mask/contour/landmark viewer, or
  comparison view.
- Only `ai_configured` from `/api/health` is consumed by the frontend
  (`qaApi.js`), so extending the CV health payload is low risk.

## 9. Known bugs and limitations

1. OCR is reported unavailable despite the Tesseract binary being installed.
2. Health reports YOLO/segmentation readiness from package import only; model
   load and a smoke prediction are never verified.
3. `CV_DEVICE=auto` is echoed verbatim; actual CUDA resolution happens inside
   detector/segmentation and is not surfaced or verified.
4. Pixel bounding boxes are relative to the resized analysis image; only
   normalized boxes and the `scale` field preserve the relationship to the
   original. No transform helper exists.
5. EXIF orientation behavior relies on OpenCV decode defaults and is not
   recorded in evidence.
6. Detection/segmentation thresholds are hardcoded, not configurable.
7. No processing timeout; a slow model blocks a worker indefinitely.
8. Segmentation masks are discarded, so pixel-level evidence cannot be
   reviewed or persisted.
9. Depth module is a stub and must not be treated as implemented.
10. The IoU "occlusion" hint is bbox-only and must not be read as proof of
    depth ordering (the UI does not yet surface it).

## 10. Recommended implementation changes

- M1: add a model registry with honest runtime states; a device manager that
  verifies CUDA and documents CPU fallback; a preprocessing module that records
  original dimensions/scale/orientation transforms; centralized confidence and
  timeout configuration; richer health details without changing the existing
  `modules` string map.
- M2/M3/M4: classification, detection, segmentation with persisted artifacts.
- M5: geometry and spatial evidence with an explicit coordinate contract.
- M7/M8: embeddings and pgvector storage with model-version isolation.
- M9: comparison and QA integration.
- M10: evidence viewer and overlays in the existing UI.
- M11: automated tests, dataset, performance and failure testing.

## 11. Files likely to be modified

- `backend/app/config.py`
- `backend/app/main.py` (health extension)
- `backend/app/services/cv/engine.py`, `opencv_analyzer.py`, `detector.py`,
  `segmentation.py`, `ocr.py`, `landmarks.py`, `depth.py`, `spatial.py`
- New: `backend/app/services/cv/registry.py`, `device.py`, `preprocess.py`
- `backend/README`-level docs (`README.md`), `.env.example`
- `backend/scripts/check_cv.py` and new verification script
- Later milestones: `models.py`, Alembic `0003+`, `batch_processing.py`,
  session/batch routes and schemas, `AnalysisPanel.jsx`

## 12. Risks to existing workflows

- Health contract: existing consumers read `computer_vision.modules.*` as
  strings. Keep that map unchanged; add detail fields alongside it.
- Evidence contract: chat fallback and `AnalysisPanel` read `quality`, `colors`,
  `detections`, `segmentation`, `ocr`, `landmarks`, `spatial`. Keep those keys
  and their shapes stable.
- Optional extras can pull incompatible NumPy/MediaPipe builds; keep them out
  of the base image until verified.
- YOLO weights download on first use into the container working directory;
  needs network and writable `/app` (the image chowns `/app` to the app user).
- CPU-only hosts: automatic CUDA selection must verify torch + CUDA runtime, not
  just presence of an NVIDIA device.
- No database changes are required for M1; migrations stay untouched.

## Verification baseline

- `scripts/check_batch.py`: 17/17 PASS (previous milestone).
- `scripts/check_cv.py`: 13/13 PASS on the container and a keyless local instance.
- `npm run build` passes.
- Live stack: four containers healthy; `/api/health` `status=ok`, queue `redis`,
  OpenCV ready.
