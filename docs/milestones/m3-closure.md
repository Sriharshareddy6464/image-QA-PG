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

No M3.4 behavior was missing, so detector code was not rewritten. The detailed review is in `docs/milestones/m3-filter-audit.md`.

## M3.5 overlay

`DetectionOverlay.jsx` overlays normalized original-image coordinates on the original Query or Batch asset URL. CSS keeps the SVG on the rendered image rectangle; source-normalized coordinates cover portrait, landscape, EXIF-oriented and large source dimensions without relying on analysis-size coordinates. Labels include ID/class/confidence, remain outside tiny boxes, and clamp near image edges. Accepted boxes are solid. Filtered boxes and reasons are dashed and hidden until toggled. A shared selected ID links box/label clicks to list-row highlighting and list-row clicks back to box highlighting. Empty, unavailable, failed and processing states are presented.

There is **no backend preview endpoint**. The original image URL is sufficient; the SVG layer is client-side and does not write the file. The overlay uses 2 px screen-space strokes (3 px when selected), 6 4 dashes for rejected detections, a dark outline, and labels measured/clamped to the image viewport. All four corner placements are tested for portrait, landscape and very wide frames. Selected rejected detections remain visible when the rejected layer is hidden. Headless Chrome verified both Query and Batch against real detector runs for portrait, landscape, EXIF-oriented and 3000x2000 images. Maximum corner alignment error was 0.020 px. Eight screenshots are in `%TEMP%\imgqa-cv2-shots`; uploaded source hashes matched the API-served image hashes before and after inspection.

The list is valid `ul > li > button`, buttons expose `aria-pressed`, and the headless run recorded zero React nesting warnings. The normalized-coordinate pure-function suite passed 9/9 tests including label layout, nested-box paint order and LF entrypoint assertions. Box selection and row selection were both exercised. No image file was modified.

## M3.6 API confirmation and gap

Both APIs exist and were exercised in `check_detection_persistence.py`:

- Query: `/api/sessions/{session_id}/images/{asset_id}/detections`, run history, and per-run detail. Responses carry `session_id`, `asset_id`, selected/latest run IDs, nested run metadata, accepted detections and filtered detections.
- Batch: `/api/batches/{batch_id}/assets/{asset_id}/detections`, run history, and per-run detail. Responses carry `batch_id`, `asset_id`, nested run metadata, accepted detections and filtered detections.
- Parent/asset/run association, historical runs, accepted/filtered separation, ownership errors and cleanup passed the HTTP persistence checks.

**Accepted difference from implementation-plan §7:** the persisted-run API envelope is nested (`run` plus detections) and does not implement the plan's proposed `include_filtered=false` query parameter or direct top-level aliases for `status`, `counts`, `image`, `analysis_size`, `thresholds`, `model_provenance`, `class_coverage`, `identity_scope` and `note`. Most metadata is present under `run`; image dimensions are on detection objects. The plan also describes 404 before analysis and 409 while processing, whereas the persisted-run route returns 404 when no run exists and selects only persisted runs. M3.6 keeps the existing API contract and the saved-run format is accepted in place of the plan's proposed envelope. This is the sole recorded plan difference; no API change was made.

## Commands and results

The CV-2 checks ran against standalone image `imgqa-cv2-test`, an isolated SQLite file in the test container, read-only mounts of model copies in `%TEMP%\imgqa-cv2-models`, and API port `127.0.0.1:8010`. The fresh image started through its normal `docker-entrypoint.sh`; `docker inspect` reported path `docker-entrypoint.sh`, arguments `uvicorn app.main:app --host 0.0.0.0 --port 8000`, and the health endpoint reached ready. No Compose command was run.

```powershell
docker build -t imgqa-cv2-test ./backend
docker run -d --name imgqa-cv2-backend -p 127.0.0.1:8010:8000 `
  -e DATABASE_URL=sqlite:////tmp/imgqa-cv2.db `
  -e ALLOWED_ORIGINS=http://127.0.0.1:5174,http://localhost:5174 `
  -v "$env:TEMP\imgqa-cv2-models:/app/.data/models:ro" `
  imgqa-cv2-test
docker inspect -f '{{.Path}} {{json .Args}}' imgqa-cv2-backend
docker exec -e PYTHONPATH=/app imgqa-cv2-backend python scripts/check_detection.py --base-url http://127.0.0.1:8000
docker exec -e PYTHONPATH=/app imgqa-cv2-backend python scripts/check_detection_persistence.py --base-url http://127.0.0.1:8000
docker exec -e PYTHONPATH=/app imgqa-cv2-backend python scripts/check_classification.py --base-url http://127.0.0.1:8000
docker exec -e PYTHONPATH=/app imgqa-cv2-backend python scripts/check_batch.py --base-url http://127.0.0.1:8000
cd frontend
node --test src/utils/detectionGeometry.test.js src/utils/entrypointLineEnding.test.js
npm run build
node scripts/check-overlay-headless.mjs
```

| Check | Result |
|---|---:|
| `check_detection.py` | 460 PASS, 0 skipped, 0 failures |
| `check_detection_persistence.py` | 88 PASS, 0 skipped, 0 failures |
| `check_classification.py` | 120 PASS, 0 skipped, 0 failures |
| `check_batch.py` | 18 PASS, 0 skipped, 0 failures |
| `node --test src/utils/detectionGeometry.test.js src/utils/entrypointLineEnding.test.js` | 9 pass, 0 skipped, 0 failed |
| `npm run build` | Passed; Vite 6.4.6, 56 modules transformed |
| Headless real-detection run | 8 screenshots, 0 React warnings, source hashes identical, max corner error 0.020 px |

No real Gemini call was made. The classifier test used the real local CLIP ONNX model. Detection and browser tests used the real local YOLOX-Nano ONNX model. OCR and MediaPipe remained unavailable; segmentation and depth remained disabled as expected. No requested CV-2 checks were skipped.

## Known limits

- COCO-80 explicitly does not support door, window or building detection.
- Boxes below the candidate floor cannot be inspected because the model stage does not preserve coordinates for them; their count is reported separately.
- Small, occluded and distant objects can be missed; a missing detection is not proof of absence.
- Local image-size before comparison is unavailable because no prior `imgqa` image was present.
