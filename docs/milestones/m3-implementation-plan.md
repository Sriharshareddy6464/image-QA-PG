# M3 Implementation Plan — Object Detection

Status: planning only. No M3 implementation code has been started.
Prerequisite: M2 closure checks are complete (`docs/milestones/m2-closure.md`, commits `d33e601` and `a7041d6`).
Roadmap reference: `docs/planning/visioninteligence.md` M3.1-M3.6 and acceptance criteria. M4 (segmentation), M6 tracking, M7 embeddings and depth estimation remain out of scope for M3.

## 1. Goals and non-negotiable constraints

M3 adds object detection as a **separate evidence stage** answering "what objects are present and where are they?" It does not alter the two M2 layers:

- `asset_role` stays metadata-only (`uses_image_pixels: false`, upload/project context only).
- `classification` stays pixel-content-only zero-shot CLIP evidence; it never emits roles or identities.
- Existing CV evidence contract is preserved: top-level keys `status`, `engine`, `image`, `preprocessing`, `quality`, `colors`, `asset_role`, `detections`, `spatial`, `classification`, `segmentation`, `ocr`, `landmarks`, `depth`, `duration_ms`, `cache_ttl_seconds`; legacy seven-module health keys (`opencv`, `yolo`, `segmentation`, `classification`, `ocr`, `mediapipe`, `depth`); existing `detections` keys used by `classification.person`, `spatial.build`, batch persistence and frontend facts (`status`, `model`, `device`, `threshold`, `coordinate_space`, `analysis_size`, `detections[].class/class_id/confidence/bbox/bbox_pixels`, `counts.total/person`, `note`).
- Query, Project and Batch workflows keep their existing APIs and behavior; no Project parser/storage changes are planned.
- All detections store coordinates traceable to the **original uploaded image pixel space**, with normalized coordinates also available. Source image bytes are never modified.
- Person detection reports only the generic `person` class and box. It must never be presented as, or extended to, character identity recognition, face recognition or name matching. No identity fields, character names, face embeddings or tracking IDs in M3.
- No M4/M6/M7/depth work: do not add segmentation masks, tracking, embeddings, metric depth or new model downloads beyond the selected detection model.

## 2. Current gap analysis (baseline)

Current implementation (`backend/app/services/cv/detector.py`, `engine.py`, `preprocess.py`, `spatial.py`, `registry.py`, `routes/sessions.py`, `routes/batches.py`, `services/batch_processing.py`, `frontend/src/components/AnalysisPanel.jsx`):

- `detector.detect(image)` uses optional `ultralytics` YOLO, returns `class`, `class_id`, `confidence`, normalized `bbox`, `bbox_pixels` in **analysis image space**, `coordinate_space: "analysis_image_pixels"`, `analysis_size`, `counts`, note disclaimer.
- `_weights()` falls back to a bare model name, which lets Ultralytics auto-download weights at inference; there is no pinned detection model artifact or checksum, no license/version provenance in evidence.
- Detections lack stable IDs, centroid fields, canonical format declaration, original-image pixel coordinates and explicit original width/height in the detections stage. `preprocess.to_source_bbox`/`to_source_pixels` already exist but are unused by the detector.
- `model.predict(conf=confidence, ...)` discards below-threshold boxes; there is no minimum object size filter, optional class filtering, low-confidence candidate preservation, truncation accounting, or configurable NMS.
- No visualization endpoint or overlay; no dedicated batch detection evidence HTTP route (Query has `GET /api/sessions/{session_id}/images/{asset_id}/analysis`; batch evidence is stored via `BatchStore.add_evidence` / `evidence_for_asset` but not exposed as a detection endpoint).
- Engine already isolates the detection stage with try/except and timeout checks, `spatial.build` consumes normalized `bbox`, `classification._person_block` consumes `detections.counts.person` only when `status == "ok"`, and `batch_processing._persist_evidence` stores the `detections` section with average confidence.
- Registry currently reports `yolo` via `_ultralytics_entry` as `unavailable` when `ultralytics` is absent; ultralytics is not installed in the closure container.

## 3. M3.1 — Local detector evaluation and selection

### Candidate evaluation

Add `backend/scripts/benchmark_detection.py` and a fixture manifest under `backend/scripts/fixtures/detection/` (licensed sources recorded in `SOURCES.md`, SHA-256 pinned; reuse the 7 M2 fixtures plus multi-object, small-object, large-image and synthetic-box fixtures).

Evaluate at least two local model candidates on CPU in the container, including:

1. Ultralytics YOLO-family lightweight weights (e.g. YOLOv8n / YOLO11n, COCO-80) via `ultralytics`.
2. At least one permissively licensed ONNX-oriented detector candidate with local CPU support (for example YOLOX-Tiny/Nano Apache-2.0 or an equivalent ONNX detector) to compare against Ultralytics licensing/runtime constraints.
3. Only if Door/Window/Building coverage is otherwise unavailable, evaluate a local open-vocabulary detector candidate (e.g. OWL-family) for feasibility (CPU latency, model size, license, ONNX/runtime compatibility). Do not install multiple large models without benchmark justification.

Record for each candidate:

- License (package and weights), source URL, model version, artifact size, SHA-256, required runtime/version.
- CPU cold-load time, median/p95 inference latency at `CV_IMAGE_MAX_DIMENSION=2048` and inference size `960`, peak memory if measurable.
- Accuracy on the detection fixture set: person/common-object precision/recall/mAP at IoU 0.5 (per-class and grouped), multiple-object recall, large-image small-object recall, duplicate/NMS behavior.
- Class coverage matrix against M3.2; local/offline execution; compatibility with current Python 3.11 container.

Selection gate: choose one primary model based on measured results, size, latency, license and class coverage; write `docs/evaluations/object-detection-evaluation.md` with actual commands/tables/skips/limits and record the chosen model/version/checksum/license in code and evidence. **Do not claim a candidate works without executing it.** If no candidate satisfies person/common-object coverage and acceptable CPU performance, stop and report the blocker before integration.

### Model provisioning

- Add `backend/scripts/download_detection_model.py` modeled on the M2 downloader: pinned URL(s), expected byte size and SHA-256, atomic `.part` download, digest verification, `--dir`/`--force`, default directory `CV_MODEL_DIR / "detection"` (i.e. `/app/.data/models/detection`, persisted by the existing `./backend/.data:/app/.data` bind mount; `.data/` stays gitignored).
- Add explicit detection model config (`CV_DETECTION_MODEL_ID`, `CV_DETECTION_MODEL_DIR`/artifact path, version, SHA-256, license, source) and optional runtime requirements file/pin for the selected backend (keep detection dependencies separate from classifier deps or documented in `requirements-cv.txt`; do not bundle weights in git or image).
- Remove implicit runtime weight download: if the pinned local artifact is missing, return structured `status: "unavailable"`/`"failed"` with a clear error and skip only the detection stage; inference must not fetch from the network.
- Record runtime package version, model artifact checksum and license in `detections.model_provenance` and registry module details (`yolo` entry plus capability detail; keep legacy keys).

## 4. M3.2 — Class taxonomy and identity boundary

Create a documented taxonomy mapping detector class ids to M3 groups while preserving raw `class`/`class_id`:

- `person` → group `person` (generic person only).
- `animal` → COCO animal classes (bird, cat, dog, horse, sheep, cow, elephant, bear, zebra, giraffe) or selected model equivalents.
- `vehicle` → bicycle, car, motorcycle, airplane, bus, train, truck, boat, etc. per selected model.
- `furniture` → chair, couch, bed, dining table and documented equivalents (e.g. toilet if model supports; document exact mapping).
- `door`, `window`, `building` → supported only if the selected detector provides corresponding classes or open-vocabulary prompts with evaluated accuracy. COCO YOLO does **not** contain these classes; never map an unrelated class to them. If unsupported by the selected primary model, expose `class_coverage` with `"status": "unsupported"` (and optionally a second evaluated adapter if the M3.1 license/performance gate passes). Report this as an explicit scope status rather than silently omitting it.
- Other supported common objects → group `other` with raw `class` retained; unknown raw classes remain `other` rather than being dropped as class-filter noise.

Include a constant stage `note` and `identity_scope` field stating object detection reports visible object/person boxes only and never establishes character identity; tests assert no identity claims or fields appear.

## 5. M3.3/M3.4 — Detection contract, coordinates and filtering

### Backward-compatible evidence contract

Keep existing `detections` stage keys and semantics, extended additively:

```jsonc
{
  "status": "ok",                          // ok | unavailable | failed | disabled | skipped
  "model": "chosen-model-id",              // legacy string kept
  "model_provenance": {
    "id": "chosen-model-id", "version": "1.2.3", "framework": "onnxruntime|ultralytics",
    "framework_version": "x.y.z", "device": "cpu", "license": "Apache-2.0|AGPL-3.0|...",
    "source": "...", "artifact": "/app/.data/models/detection/...", "sha256": "...",
    "nms_iou": 0.45, "bbox_format": ["x_min", "y_min", "x_max", "y_max"],
    "coordinate_space": "source_image_pixels", "stage_version": "1.0"
  },
  "device": "cpu",
  "threshold": 0.25,                       // legacy acceptance threshold
  "thresholds": {
    "acceptance_confidence": 0.25, "candidate_floor": 0.05,
    "min_size_px": 16, "classes": [], "nms_iou": 0.45, "max_detections": 80
  },
  "coordinate_space": "analysis_image_pixels",   // legacy bbox_pixels space kept
  "canonical_coordinate_space": "source_image_pixels",
  "bbox_format": ["x_min", "y_min", "x_max", "y_max"],
  "image": {"width": 3000, "height": 1500},       // original decoded image dims
  "analysis_size": {"width": 1500, "height": 750},
  "scale": 0.5,
  "detections": [                                  // accepted detections, deterministic order
    {
      "detection_id": "det_0001",
      "class": "person", "class_id": 0, "category_group": "person",
      "confidence": 0.9123,
      "bbox": {"x1": 0.1, "y1": 0.2, "x2": 0.4, "y2": 0.8},     // legacy normalized
      "bbox_pixels": {"x1": 150, "y1": 150, "x2": 600, "y2": 600}, // legacy analysis pixels
      "bbox_normalized": {"x_min": 0.1, "y_min": 0.2, "x_max": 0.4, "y_max": 0.8},
      "bbox_source_pixels": [300, 300, 1200, 1200],             // canonical original pixels
      "centroid_source_pixels": [750, 750],
      "centroid_normalized": {"x": 0.25, "y": 0.5},
      "image_width": 3000, "image_height": 1500,
      "decision": "accepted", "filter_reasons": []
    }
  ],
  "filtered_detections": [ ... same detection shape with decision "filtered" and reason ... ],
  "counts": {"total": 1, "person": 1, "candidates": 3, "filtered": 2, "truncated": 0, "by_group": {"person": 1}},
  "class_coverage": { "door": "unsupported", "window": "unsupported", "building": "unsupported", ... },
  "identity_scope": "No character identity inference; person class only.",
  "note": "Object detection does not establish character identity."
}
```

Coordinate rules:

- Original dimensions and `scale` come from `PreparedImage.geometry()` / `preprocess`; use `preprocess.to_source_bbox` and `to_source_pixels` (dividing analysis coordinates by `scale`) and clamp to `[0, original_width] x [0, original_height]`.
- Coordinates are in the original image pixel space as decoded by OpenCV (EXIF orientation applied at decode; original file on disk unchanged); state this explicitly in the stage and docs. Verify alignment against the served image in frontend/browser.
- Keep `bbox_pixels` in analysis pixels for legacy consumers; canonical original pixels are `bbox_source_pixels` (or equivalent explicit fields) with `bbox_format` documented as `[x_min, y_min, x_max, y_max]`.
- Round source pixels consistently (e.g. 2 decimal places or nearest pixel for pixel ints; document choice) and normalized values to 4 decimals; preserve confidence at 4 decimals without post-filter clipping.
- Stable IDs: filter/score deterministically, sort by `(-confidence, class_id, x_min, y_min, x_max, y_max)`, then assign `det_0001...`; region entries in `spatial` keep legacy keys and add `detection_id` additively. `spatial.build` continues consuming accepted `detections` normalized bboxes; classification person count derives from accepted `detections` only.

Filtering behavior:

- Query model at a low `CV_DETECTION_CANDIDATE_FLOOR` (default chosen in evaluation, <= acceptance threshold) so low-confidence boxes are captured as candidates instead of discarded at inference. Apply acceptance threshold `CV_DETECTION_CONFIDENCE` (existing default 0.25); rejected boxes go to `filtered_detections` with `filter_reasons: ["below_threshold"]`.
- Use the selected model's supported NMS (configure `iou=CV_DETECTION_NMS_IOU`, record it); document that backend NMS-suppressed boxes are removed inside the model and note NMS configuration in provenance. Do not add a custom NMS reimplementation unless required by the selected backend.
- Apply minimum object size in original pixel space (`CV_DETECTION_MIN_SIZE_PX`, default calibrated during evaluation, configurable) and optional class allowlist/denylist (`CV_DETECTION_CLASSES`); rejected boxes remain in `filtered_detections` with `below_min_size` / `class_filtered` reasons. A box failing multiple rules records all reasons.
- Cap output deterministically (`CV_DETECTION_MAX_DETECTIONS`, default 80 to preserve existing cap) and report overflow via `truncated` count/reason rather than silent loss; cap candidates with explicit accounting.
- Low-confidence/filtered results are never promoted to facts in UI/chat; confidence is always carried; classification person count uses accepted detections only and remains null when status is not `ok`.

Failure isolation:

- Stage try/except remains in `engine.analyze`; missing runtime, missing/corrupt weights, unsupported model output or image errors produce structured `status: "failed"/"unavailable"` with `error`, empty `detections`, explicit `counts` (`total: 0, person: 0`, `candidates: 0`, `filtered: 0`) and do not break `asset_role`, `classification`, `spatial` or other sections. `engine.modules.yolo` reports the stage status.

## 6. M3.5 — Detection visualization

Backend (optional convenience endpoint, no source mutation):

- Add `GET /api/sessions/{session_id}/images/{asset_id}/detection-preview` returning an in-memory PNG (OpenCV draw boxes, class labels, confidence, detection IDs; optional `include_filtered=true` with dashed/distinct style; optional `max_dimension`; `Cache-Control: no-store`). Read original asset bytes, draw onto a copy, return bytes; never write the original file or derive files on disk.
- Add matching `GET /api/batches/{batch_id}/assets/{asset_id}/detection-preview` from persisted batch asset original + detection evidence if straightforward; keep behavior reported honestly in tests if batch preview is deferred.
- Validation: 404 asset/analysis missing, 409 analysis not ready/unsupported, 200 image response with dimensions matching source; headers/content-type correct.

Frontend:

- Extend `frontend/src/components/AnalysisPanel.jsx` (and a new `DetectionOverlay.jsx` component) to display the original asset image with an SVG overlay aligned using normalized original-image coordinates (`viewBox="0 0 1 1"`, `preserveAspectRatio="none"` over the image), showing box, class, confidence and detection ID; list accepted detections and an expandable/inspectable filtered/low-confidence list; show `class_coverage`/unsupported status and identity-scope disclaimer; keep existing EvidenceFacts text/fields and re-run behavior intact. Do not replace the original image source.
- If backend preview is used, ensure overlay geometry still aligns when the browser scales the image; prefer client SVG overlay so the original image endpoint remains untouched and responsive.
- Test with browser interactive flow: upload multi-object fixture, analyze, verify overlay box pixel alignment against rendered image and that the original asset bytes/hash are unchanged after viewing.

## 7. M3.6 — Structured detection APIs and traceability

- Existing Query analysis endpoint `GET /api/sessions/{session_id}/images/{asset_id}/analysis` keeps returning full evidence with the extended `detections` stage.
- Add `GET /api/sessions/{session_id}/images/{asset_id}/detections` returning a structured detection payload: `asset_id`, `analysis_id`, `status`, `detections`, `filtered_detections` (default included; optional `include_filtered=false`), `counts`, `image`, `analysis_size`, `thresholds`, `model_provenance`, `class_coverage`, `identity_scope`, `note`. Use `?include_filtered=false` for compact view; 404 if no analysis, 409 if analysis not ready, 200 with structured status (`ok`/`disabled`/`unavailable`/`failed`) for ready analysis so detection failures are inspectable.
- Add `GET /api/batches/{batch_id}/assets/{asset_id}/detections` (or evidence read route) backed by `BatchStore.evidence_for_asset` (`evidence_type="detections"`), returning batch_id/asset_id plus the persisted detections stage; preserve existing batch routes and processing/intelligence payloads. Include source traceability (`batch_id`/`asset_id`; query `session_id`/`asset_id` from path/record).
- Ensure `batch_processing._persist_evidence` continues storing the extended `detections` JSON under `evidence_type="detections"` (JSON column supports additive fields; no DB migration expected, verify with migration check). Average confidence persistence remains compatible; model name extraction uses legacy `model` string; `counts.total/person` semantics unchanged for `objects`/`people` metadata.
- Keep response schemas explicit (Pydantic route response models/dicts) and preserve existing schema fields (`AssetAnalysisRecord.evidence` etc).

## 8. Configuration, registry and compatibility

New/updated environment variables (documented in `.env.example` and `README.md`; default values validated in code, no secrets):

- `CV_DETECTION_ENABLED` (existing `YOLO_ENABLED` alias/behavior preserved), `CV_DETECTION_MODEL_ID`/path, `CV_DETECTION_CONFIDENCE` (acceptance, existing 0.25), `CV_DETECTION_CANDIDATE_FLOOR` (new), `CV_DETECTION_MIN_SIZE_PX` (new), `CV_DETECTION_CLASSES` (optional comma list), `CV_DETECTION_NMS_IOU` (new), `CV_DETECTION_MAX_DETECTIONS` (default 80), `CV_DETECTION_MODEL_DIR`/`CV_MODEL_DIR`, `CV_DETECTION_SHA256` (expected checksum recorded from downloader).
- Keep `YOLO_MODEL` compatibility where practical or deprecate with documented mapping; update registry `_ultralytics_entry`/new framework entry to show selected framework/model/version/artifact/checksum/license/verified while keeping `MODULE_ORDER` and legacy health map unchanged.
- `CV_PIPELINE_VERSION`: bump default from `1.0` to `1.1` (config-overridable) and add `detections.model_provenance.stage_version`; update tests/config docs; existing stored evidence remains readable (additive fields only). If review prefers not changing global version, record `detection_stage_version: "1.0"` only; decide before implementation and keep consistent.
- Engine stage order unchanged: `asset_role` → decode → detection → spatial → classification → segmentation/OCR/landmarks/depth; detection failure isolation and timeout budget preserved. `classification` still consumes person counts only when detection status is `ok`; `asset_role` untouched.
- `requirements`/provisioning: add chosen detection runtime pin; update README install/reproduce commands and persistent model dir; note optional runtime packages remain container-local after recreate (M2 limitation) while model artifacts persist via bind mount; avoid inference-time downloads.

## 9. Tests and acceptance verification

Add `backend/scripts/check_detection.py` (real local model path; explicit skip/fail reporting if artifact/runtime absent; no external API calls) and extend relevant scripts:

1. **Model works locally**: pinned artifact verified by SHA-256, runtime imports, real inference returns `status: "ok"`, provenance/version/checksum/license present; failure path (missing artifact/runtime) returns isolated structured `failed`/`unavailable` while other evidence sections remain.
2. **Multiple objects**: multi-object fixture returns >=2 accepted detections with distinct IDs/classes/confidences; person count matches accepted person boxes; no identity fields/claims.
3. **Coordinate mapping**: test images at multiple sizes (including >2048 downscaled analysis and EXIF orientation) map `bbox_source_pixels`/`bbox_normalized`/centroid to original pixel bounds within tolerance; `bbox_pixels` legacy analysis-space values remain consistent; box inside original bounds; format `[x_min, y_min, x_max, y_max]`.
4. **Filtering/confidence**: confidence values preserved; boxes below acceptance threshold appear in `filtered_detections` with `below_threshold`; min-size/class filters preserve rejected boxes with reasons; candidate floor and max cap accounting (`truncated`) tested; NMS config recorded; accepted `counts.total/person` only counts accepted.
5. **Visualization alignment**: preview/frontend overlay uses original image coordinates; draw test confirms plotted corners align with source pixels; original image bytes/hash unchanged before/after visualization; browser overlay checked in interactive flow.
6. **APIs and traceability**: Query analysis + `/detections`, Batch `/detections` return structured JSON with asset/session/batch traceability, original dimensions/coords, model provenance, class coverage, filtered list; existing analysis/evidence payload keys unchanged; existing Query/Batch/Project tests pass.
7. **M2 preservation**: `asset_role` metadata-only behavior unchanged; `classification` fixture predictions/labels unchanged (except person count may now be populated from real accepted detections when detection available); role-separation HTTP test still passes; existing seven-module health keys preserved; segmentation/depth remain disabled and M4/M6/M7 fields absent.
8. **Regression suite** to run and record with exact commands/results/skips in `docs/milestones/m3-closure.md` (or equivalent):
   - `check_detection.py --base-url ...` (real detector; record model/fixture results).
   - `check_cv_foundation.py --base-url ...` (detection threshold check now passes when model installed; note any env skip).
   - `check_classification.py --base-url ...`.
   - `check_cv.py --base-url ...` (expected external `--chat` skip unchanged).
   - `check_batch.py --base-url ...`.
   - `check_projects.py` (isolated SQLite) and `check_projects.py --postgres` via `docker compose run`.
   - `backend/scripts/benchmark_detection.py` and model docs.
   - Frontend `npm run build` + live HTTP + browser overlay/upload interactive smoke.
   - Persistence test: recreate backend, verify detection model artifact SHA-256/size persists through `.data/models/detection`; verify detection health/readiness after provisioned runtime.

## 10. Implementation sequence and commit boundaries

1. **M3.1 evaluation**: fixtures/license manifest, `benchmark_detection.py`, `download_detection_model.py`, `docs/evaluations/object-detection-evaluation.md`; execute benchmark, select and pin model; resolve Door/Window/Building coverage and license gate.
2. **Contract/config/registry**: taxonomy, detector refactor (IDs, coordinates, filtering/candidates, provenance), config/env/requirements, downloader tests.
3. **Engine + persistence + APIs (M3.6)**: verify spatial/classification compatibility, add Query/Batch detection endpoints and traceability, tests.
4. **Visualization (M3.5)**: preview endpoint and frontend overlay/list + tests.
5. **Closure**: full regression suite, `docs/milestones/m3-closure.md` with actual commands/results/skips/limitations, update README; commit milestones separately; do not push.

## 11. Risks and decisions required during M3.1

- **License**: Ultralytics YOLO is AGPL-3.0; permissive ONNX alternatives may differ in accuracy/class coverage. Select with explicit license acceptance or choose permissive model; record license in evidence/docs.
- **Class coverage**: COCO detectors lack door/window/building; either evaluate a suitable local open-vocabulary/custom detector within CPU/size/license constraints or expose them explicitly as unsupported with product sign-off — do not fake support.
- **Runtime provisioning**: optional packages do not survive container recreation (M2 limitation); model files persist under `.data/models/detection`; decide whether to bake detection runtime dependencies or document explicit post-recreate install, while keeping inference offline.
- **EXIF/resizing alignment**: coordinate tests must cover EXIF-oriented and downscaled images; browser display orientation must match source coordinate space.
- **Payload size/latency**: preserving filtered candidates increases JSON size and CPU cost at low candidate floor; calibrate floor/caps on fixtures and report actual latency/size.
- **No M4+ creep**: keep segmentation/depth flags untouched and do not add masks, tracking, embeddings or character identity features; person class remains generic.
