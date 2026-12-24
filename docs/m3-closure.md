# M2 / M3 Closure Record

Scope: M2 classifier image availability and M3.4 filtering, M3.5 overlay, M3.6 API review. No segmentation (M4), geometry (M5), tracking/face matching (M6), embeddings (M7), new model, or dependency was added. Classifier runtime dependencies were already listed in `requirements-classifier.txt`; the Dockerfile now installs that file on every build. Model inference remains local and offline.

## M2 classifier availability

The supplied root cause was confirmed in `backend/Dockerfile`: `requirements-classifier.txt` was copied but omitted from the `pip install` invocation. The image build now installs it. Before status was reported as `unavailable` in the running application; that owner application was not accessed. In the isolated rebuilt image, `check_classification.py` reported `model=ready (deps=True, files=True)` and the health endpoint reported classification `ready` after local inference with the copied CLIP files.

Image size: there was no local image named `imgqa` before the build, so a before size was unavailable. The new `imgqa-cv-test:latest` image measured **1.23 GB** after the build. The image adds runtime dependencies; model files were mounted read-only from a temporary copy for tests, not baked into this image.

## M3.4 filtering audit

| Requirement | Code location | Test | Result |
|---|---|---|---|
| Candidate floor and acceptance threshold | `backend/app/services/cv/detector.py`, `_decode_candidates`, `_postprocess` | `backend/scripts/check_detection.py`, threshold and candidate accounting assertions | Pass; all 460 assertions pass |
| NMS and recorded IoU | `detector.py`, `_class_aware_nms`, `_thresholds`, `_provenance`, `_postprocess` | `check_detection.py`, threshold/provenance and NMS accounting assertions | Pass; all 460 assertions pass |
| Minimum size measured in source pixels | `detector.py`, source mapping before `below_min_size` | `check_detection.py`, source coordinate and filter semantics assertions | Pass; all 460 assertions pass |
| Optional class allowlist and denylist | `detector.py`, `_thresholds` and `class_filtered` | `check_detection.py`, filter semantics/accounting assertions | Pass; all 460 assertions pass |
| Preserve every applicable reason | `detector.py`, independent reason accumulation in `_postprocess` | `check_detection.py`, filtered object reason assertions | Pass; all 460 assertions pass |
| Cap output with explicit truncated count | `detector.py`, `truncated_by_max_detections` and `counts.truncated` | `check_detection.py`, cap/accounting assertions | Pass; all 460 assertions pass |
| Count accepted people only | `detector.py`, `person_count` over `accepted_output` | `check_detection.py`, `counts.total/person` assertions | Pass; all 460 assertions pass |

No M3.4 behavior was missing, so detector code was not rewritten. The detailed review is in `docs/m3-filter-audit.md`.

## M3.5 overlay

`DetectionOverlay.jsx` overlays normalized original-image coordinates on the original Query or Batch asset URL. CSS keeps the SVG on the rendered image rectangle; source-normalized coordinates cover portrait, landscape, EXIF-oriented and large source dimensions without relying on analysis-size coordinates. Labels include ID/class/confidence, remain outside tiny boxes, and clamp near image edges. Accepted boxes are solid. Filtered boxes and reasons are dashed and hidden until toggled. A shared selected ID links box/label clicks to list-row highlighting and list-row clicks back to box highlighting. Empty, unavailable, failed and processing states are presented.

There is **no backend preview endpoint**. The original image URL is sufficient; the SVG layer is client-side and does not write the file. Unit coverage for the pure normalized-box/label-position functions passed 3/3 tests. Detector checks also reported source bytes unchanged.

The requested interactive browser pass and screenshots were **not completed**. Chrome could not reach the local Vite port from the initial sandbox session; after local access was enabled, the user stopped Computer Use by pressing Escape. Consequently there are no screenshot paths, and visual alignment on three uploaded images (portrait, landscape and EXIF-rotated) remains unverified in a browser. The fixture files were not changed.

## M3.6 API confirmation and gap

Both APIs exist and were exercised in `check_detection_persistence.py`:

- Query: `/api/sessions/{session_id}/images/{asset_id}/detections`, run history, and per-run detail. Responses carry `session_id`, `asset_id`, selected/latest run IDs, nested run metadata, accepted detections and filtered detections.
- Batch: `/api/batches/{batch_id}/assets/{asset_id}/detections`, run history, and per-run detail. Responses carry `batch_id`, `asset_id`, nested run metadata, accepted detections and filtered detections.
- Parent/asset/run association, historical runs, accepted/filtered separation, ownership errors and cleanup passed the HTTP persistence checks.

**Gap against implementation-plan §7:** the persisted-run API envelope is nested (`run` plus detections) and does not implement the plan's proposed `include_filtered=false` query parameter or direct top-level aliases for `status`, `counts`, `image`, `analysis_size`, `thresholds`, `model_provenance`, `class_coverage`, `identity_scope` and `note`. Most metadata is present under `run`; image dimensions are on detection objects. The plan also describes 404 before analysis and 409 while processing, whereas the persisted-run route returns 404 when no run exists and selects only persisted runs. Existing M3.3 API contracts and persistence tests pass, but this response-shape/compact-filter gap remains open and M3.6 is not claimed fully conformant to §7.

## Commands and results

All backend checks ran against the standalone `imgqa-cv-test` image, an isolated SQLite file in the test container, read-only mounts of model copies in `%TEMP%\imgqa-cv-models-20261224`, and API port `127.0.0.1:8010`. No Compose command was run. The entrypoint script has CRLF line endings and the first container launch failed with `exec ... docker-entrypoint.sh: no such file or directory`; the container was removed and the same image was launched with direct `uvicorn` as its entrypoint and the same SQLite/model settings.

```powershell
docker build -t imgqa-cv-test ./backend
docker run -d --name imgqa-cv-test-backend -p 127.0.0.1:8010:8000 `
  -e DATABASE_URL=sqlite:////tmp/imgqa-cv-test.db `
  -v "C:\Users\Sriharsha\AppData\Local\Temp\imgqa-cv-models-20261224:/app/.data/models:ro" `
  --entrypoint uvicorn imgqa-cv-test app.main:app --host 0.0.0.0 --port 8000
docker exec -e PYTHONPATH=/app imgqa-cv-test-backend python scripts/check_cv_foundation.py --base-url http://127.0.0.1:8000
docker exec -e PYTHONPATH=/app imgqa-cv-test-backend python scripts/check_detection.py --base-url http://127.0.0.1:8000
docker exec -e PYTHONPATH=/app imgqa-cv-test-backend python scripts/check_detection_persistence.py --base-url http://127.0.0.1:8000
docker exec -e PYTHONPATH=/app imgqa-cv-test-backend python scripts/check_classification.py --base-url http://127.0.0.1:8000
docker exec -e PYTHONPATH=/app imgqa-cv-test-backend python scripts/check_cv.py --base-url http://127.0.0.1:8000
docker exec -e PYTHONPATH=/app imgqa-cv-test-backend python scripts/check_persistence.py
docker exec -e PYTHONPATH=/app imgqa-cv-test-backend python scripts/check_projects.py
docker exec -e PYTHONPATH=/app imgqa-cv-test-backend python scripts/check_batch.py --base-url http://127.0.0.1:8000
cd frontend
node --test src/utils/detectionGeometry.test.js
npm run build
```

| Check | Result |
|---|---:|
| `check_cv_foundation.py` | 39 passed, 0 skipped, 0 failed |
| `check_detection.py` | 460 passed, 0 skipped, 0 failed |
| `check_detection_persistence.py` | 88 passed, 0 skipped, 0 failed |
| `check_classification.py` | 120 passed, 0 skipped, 0 failed |
| `check_cv.py` | 13 passed, 0 skipped, 0 failed |
| `check_persistence.py` | 13 passed, no skips or failures reported |
| `check_projects.py` | 18 passed, no skips or failures reported |
| `check_batch.py` | 18 passed, 0 skipped, 0 failed |
| `node --test src/utils/detectionGeometry.test.js` | 3 passed, 0 skipped, 0 failed |
| `npm run build` | Passed; Vite 6.4.6, 56 modules transformed |

No real Gemini call was made. Query CV's keyless reply used local measurements; Batch chat generated a local prompt. The classifier test used the real local CLIP ONNX model. Detection tests used the real local YOLOX-Nano ONNX model. OCR and MediaPipe remained unavailable; segmentation and depth remained disabled as expected. Browser screenshots and browser-level overlay alignment are the only requested validation skips beyond the noted M3.6 API gap.

## Known limits

- COCO-80 explicitly does not support door, window or building detection.
- Boxes below the candidate floor cannot be inspected because the model stage does not preserve coordinates for them; their count is reported separately.
- Small, occluded and distant objects can be missed; a missing detection is not proof of absence.
- Local image-size before comparison is unavailable because no prior `imgqa` image was present.
