# M3.2 Object Detection Contract and Verification

Date: 2026-12-20
Status: implemented and verified in the `img-qa` backend; detection APIs,
persistence changes and frontend overlays are intentionally out of scope for
this milestone.

## 1. Scope and model decision

M3.1 selected **YOLOX-Nano** (`yolox_nano.onnx`, release `0.1.1rc0`) as the
primary object-detection model. M3.2 implements it as a separate, local-only
evidence stage under the existing `detections` evidence key.

In scope:

- Pinned local ONNX artifact loading with no inference-time downloads.
- Readiness verification before reporting the detector ready.
- COCO-80 taxonomy, category groups and explicit unsupported classes.
- Original-image pixel and normalized coordinates using the existing
  preprocessing transforms.
- Deterministic detection IDs and ordering.
- Separate candidate, NMS-output, application-accepted and
  application-filtered accounting with preserved filter reasons.
- Provenance metadata and structured graceful degradation.
- M2 preservation: `classification` and `asset_role` semantics, existing CV
  evidence keys, Query/Batch/Project workflows and `/api/health` compatibility.

Out of scope for M3.2: detection API endpoints, persistence/schema changes,
frontend overlays, segmentation, depth, tracking, embeddings, face recognition,
character identity, names and M3.4/M3.5 work.

## 2. Model provenance and runtime

| Field | Value |
| --- | --- |
| Model ID | `yolox-nano-onnx-0.1.1rc0` |
| Model version / release | `0.1.1rc0` |
| Architecture / input | YOLOX-Nano ONNX, fixed `[1, 3, 416, 416]` float32 |
| Output tensor | `[1, 3549, 85]` (4 box values, 1 objectness, 80 class scores) |
| Class space | COCO-80 |
| Artifact | `yolox_nano.onnx` |
| Artifact size | `3,659,407` bytes (fixed expected size) |
| Artifact SHA-256 | `c789161ed43c8269fcd4e67c67eeeb4e80c622da2eb296a20bc6007bd18a0b7d` |
| Source URL | `https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_nano.onnx` |
| License | `Apache-2.0` (repository license) |
| License caveat | `Megvii-BaseDetection/YOLOX` repository is Apache-2.0, but release asset `0.1.1rc0` has no separate LICENSE file. Verify exact model-weight provenance before commercial deployment. |
| Runtime | ONNX Runtime `1.20.1`, `CPUExecutionProvider` |
| Runtime versions observed in container | Python `3.11.9`, NumPy `2.2.1`, OpenCV `4.10.0` (M2 CLIP regression also reported tokenizers `0.21.4`) |
| Default model directory | `CV_MODEL_DIR/detection` → `/app/.data/models/detection` in Compose |
| Default artifact path | `/app/.data/models/detection/yolox_nano.onnx` inside the backend container |

The artifact directory is under the bind-mounted `backend/.data` directory and
is not committed to Git. `backend/requirements-detection.txt` pins
`onnxruntime==1.20.1`; `backend/Dockerfile` installs it with
`requirements.txt` for future image builds.

Provisioning is explicit and verifies/never downloads at inference:

```bash
docker compose exec -T backend sh -c \
  'export PYTHONPATH=/app && python scripts/download_detection_model.py --selected'
```

Observed result:

```text
OK yolox_nano.onnx (yolox_nano) — already verified
selected detector yolox-nano-onnx-0.1.1rc0 artifact(s) ready in /app/.data/models/detection
```

The M3.1 candidate copy under `.data/models/candidates/detection/` and the
selected copy under `.data/models/detection/` were both verified as 3,659,407
bytes with the same SHA-256.

Environment note: the running Compose backend container already contained
ONNX Runtime 1.20.1 (runtime-local), so this milestone did not rebuild or
recreate the backend image. Updated code was copied into the running container
with `docker compose cp backend/app/. backend:/app/app/`,
`docker compose cp backend/scripts/. backend:/app/scripts/` and
`docker compose restart backend`. A future `docker compose up --build` will
include ONNX Runtime from the updated Dockerfile and lock file.

### Detector input preprocessing

The detector follows the YOLOX-Nano export contract:

- BGR image, raw 0–255 float32 (no mean/std normalization).
- Aspect-preserving resize to fit within 416×416.
- Top-left pad with value `114`.
- Channel order NCHW.
- The ONNX graph has no NMS; decoding and class-aware NMS run in the backend.

Coordinates decoded from the model are mapped from 416×416 padded input back
to analysis-image pixels, then to original-image pixels.

## 3. Readiness contract

A detector module reports `ready` only after all checks pass. Failed checks are
retried so provisioning or fixing an artifact recovers without a restart;
successful readiness is cached for the process lifetime.

Checks recorded in `model_provenance.checks` / registry details:

1. `artifact_exists` — pinned artifact path exists as a file.
2. `artifact_size` — exact expected byte size.
3. `artifact_checksum` — SHA-256 equals the pinned value.
4. `runtime_import` — `onnxruntime` imports and reports providers.
5. `model_initialized` — `InferenceSession` initializes and input/output shapes
   match `[1, 3, 416, 416]` and `[1, 3549, 85]`.
6. `inference_success` — a warmup `session.run` on a 114-filled tensor succeeds
   and produces a valid output shape.

Failure codes and status:

| Condition | Status | `error_code` |
| --- | --- | --- |
| Artifact missing | `unavailable` | `detector_artifact_missing` |
| Artifact size differs | `failed` | `detector_artifact_size_mismatch` |
| Artifact SHA-256 differs | `failed` | `detector_artifact_checksum_mismatch` |
| ONNX Runtime import fails | `unavailable` | `detector_runtime_unavailable` |
| Session/shape initialization fails | `failed` | `detector_init_failed` |
| Warmup inference fails/output invalid | `failed` | `detector_warmup_failed` |
| Stage disabled by config | `disabled` | — |
| Engine deadline expired | `skipped` | `detector_timeout` |
| Engine wraps unexpected detector call error | `failed` | `detector_exception` |
| Internal inference/postprocess error | `failed` | `detector_inference_failed` |
| Missing/invalid decoded image or channels | `failed` | `detector_invalid_image` |
| Invalid geometry/scale for mapping | `failed` | `detector_invalid_geometry` |

Any failure returns structured evidence with empty accepted/filtered lists and
zero counts; the rest of the CV pipeline still returns `evidence.status = "ok"`
with preprocessing, quality, colors, spatial and classification preserved.
`classification.person.count` is `None` with `count_source = null` whenever
detection is not `ok`.

## 4. Detection evidence payload

`detections` preserves the legacy keys and adds M3.2 fields additively.

Base keys always present:

- `status` (`ok`, `disabled`, `skipped`, `unavailable`, `failed`)
- `model` (model ID)
- `model_provenance` — `id`, `name`, `version`, `framework`,
  `framework_version`, `device`, `providers`, `license`, `license_note`,
  `source`, `artifact`, `artifact_size_bytes`, `sha256`, `sha256_expected`,
  `input_size`, `class_space`, `nms_required_by_architecture`, `nms`,
  `nms_iou`, `preprocessing`, `bbox_format`, `coordinate_space`,
  `stage_version`, `checks`, `readiness`
- `device` (`cpu`)
- `threshold` (acceptance confidence, legacy field)
- `thresholds` — `acceptance_confidence`, `candidate_floor`, `min_size_px`,
  `classes`, `denylisted_classes`, `nms_iou`, `max_detections`
- `coordinate_space` (`analysis_image_pixels`, legacy)
- `canonical_coordinate_space` (`source_image_pixels`)
- `bbox_format` (`["x_min", "y_min", "x_max", "y_max"]`)
- `image` (`width`, `height` — original decoded dimensions, or `null` when
  unavailable)
- `analysis_size` (`width`, `height` — resized analysis dimensions)
- `scale` (reported preprocessing scale, or `null`)
- `coordinate_note`
- `detection_id_scheme`
- `detections` (accepted items)
- `filtered_detections` (application-filtered items)
- `counts` — `total`, `person`, `candidates`, `filtered`, `truncated`,
  `by_group`
- `class_coverage` — 80 COCO names marked `supported` plus `door`, `window`,
  `building` marked `unsupported`
- `identity_scope`
- `limitations`
- `note` (`Object detection does not establish character identity.`)

On non-`ok` statuses (except `disabled`): `error` and `error_code` are added.
`accounting` is present only on `status = "ok"`.

On `status = "ok"`, extra keys are:

- `counts` as above with accepted-only totals and `by_group` over accepted
  detections.
- `accounting` — `model_raw_slots`, `below_candidate_floor`,
  `model_candidates`, `nms_input`, `nms_output`, `nms_suppressed`,
  `application_evaluated`, `application_accepted`, `application_filtered`,
  `truncated`, `filtered_by_reason`.
- `timing_ms` (`total`).

### Detection item schema

Every accepted or filtered item contains:

| Field | Description |
| --- | --- |
| `detection_id` | `det_0001`… sequential deterministic ID |
| `class` | Raw COCO-80 class name |
| `class_id` | Raw COCO-80 class index |
| `category_group` | `person`, `animal`, `vehicle`, `furniture` or `other` |
| `confidence` | `objectness × best class score`, rounded to 4 decimals |
| `bbox` | Legacy normalized box `{x1, y1, x2, y2}` |
| `bbox_pixels` | Legacy analysis-image pixel box `{x1, y1, x2, y2}` (integers) |
| `bbox_normalized` | Canonical normalized box `{x_min, y_min, x_max, y_max}` |
| `bbox_source_pixels` | Canonical original-image pixels `[x_min, y_min, x_max, y_max]` |
| `centroid_source_pixels` | `[x, y]` midpoint in original pixels |
| `centroid_normalized` | `{x, y}` normalized midpoint |
| `image_width`, `image_height` | Original decoded image dimensions |
| `decision` | `accepted` or `filtered` |
| `filter_reasons` | List of reasons; empty for accepted |

Filtered items keep all measured fields and reasons so no candidate is lost.

## 5. Coordinate mapping

All analysis coordinates come from the existing M1 preprocessing path
(`services/cv/preprocess.py`). No second coordinate system was introduced.

- `bbox_pixels` (legacy): clamped to analysis dimensions, rounded to integers,
  in resized analysis-image pixels.
- `bbox_source_pixels` (canonical): mapped from analysis space with
  `preprocess.to_source_bbox(x1, y1, x2, y2, scale)`, then clamped to original
  dimensions and rounded to 2 decimals. Uses the same `scale` recorded by
  preprocessing (`analysis_long_edge / original_long_edge`).
- `bbox_normalized` / `bbox` / `centroid_normalized`: original pixel values
  divided by original width/height and rounded to 4 decimals.
- `centroid_source_pixels`: midpoint of the rounded source-pixel box, rounded
  to 2 decimals.
- `image.width` / `image.height` are the original decoded image dimensions
  (`preprocess.geometry()`).
- OpenCV applies EXIF orientation during decode (`imdecode` default); the
  original file bytes are never modified. Coordinates therefore refer to the
  decoded original orientation, and the file hash is unchanged.

Verified cases in `check_detection.py`:

- Standard fixture images: every accepted/filtered item's normalized, legacy
  pixel, source pixel, and centroid coordinates reconcile with the recorded
  image and analysis dimensions.
- EXIF orientation fixture (90° CCW pixels plus EXIF orientation 6): decoded
  dimensions are 1536×1024 and person boxes match the non-EXIF baseline within
  a small tolerance (< 0.5 px observed; test tolerance 15 px).
- Downscaled fixture (3000×2000): analysis size 2048×1365, scale
  `0.6826666666666666` reported as `0.682667`; normalized boxes match the
  baseline within ~0.002 and source-pixel coordinates exceed legacy
  analysis-pixel coordinates as expected.

## 6. Taxonomy and identity boundary

COCO-80 class names are preserved in order (`taxonomy.COCO80`). Groups:

- `person`: `person`
- `animal`: `bird`, `cat`, `dog`, `horse`, `sheep`, `cow`, `elephant`, `bear`,
  `zebra`, `giraffe`
- `vehicle`: `bicycle`, `car`, `motorcycle`, `airplane`, `bus`, `train`,
  `truck`, `boat`
- `furniture`: `chair`, `couch`, `bed`, `dining table`, `toilet` (toilet is a
  documented equivalent in this group)
- `other`: every other COCO-80 class, and any unknown raw class (preserved as
  `other`; unknown class IDs are rejected before output)

Explicitly unsupported (not mapped from unrelated classes):

- `door`
- `window`
- `building`

`class_coverage` has 83 keys: the 80 COCO names as `supported` and these three
as `unsupported`.

Person detection is generic: bounding boxes only. There is no character
identity, face recognition, naming, tracking, embeddings or face landmarks
attached to detections. `identity_scope` and `note` state this in every
payload.

## 7. Filtering, ordering, IDs and accounting

Threshold/config defaults:

| Setting | Default | Meaning |
| --- | --- | --- |
| `CV_DETECTION_CONFIDENCE` | `0.25` | Acceptance threshold (`threshold`) |
| `CV_DETECTION_CANDIDATE_FLOOR` | `0.05` | Model candidate floor before NMS; clamped to acceptance |
| `CV_DETECTION_MIN_SIZE_PX` | `16` | Minimum box side in original-image pixels |
| `CV_DETECTION_NMS_IOU` | `0.45` | Class-aware NMS IoU threshold |
| `CV_DETECTION_MAX_DETECTIONS` | `80` | Accepted cap; overflow becomes filtered/truncated |
| `CV_DETECTION_CLASSES` | empty | Optional allowlist; `-name` / `!name` entries form a denylist |

Filtering runs on raw confidence and raw source-pixel box size before output
rounding.

Pipeline accounting:

1. **Model raw slots**: 3549 decoded YOLOX slots.
   `model_raw_slots = 3549`.
2. **Candidate floor**: slots with `objectness × best class score >=
   candidate_floor` become `model_candidates`. The remainder are counted as
   `below_candidate_floor` and are not enumerated as items.
3. **NMS**: class-aware NMS on model candidates (`nms_input = model_candidates`).
   `nms_output` survivors; `nms_suppressed = nms_input - nms_output`.
4. **Application evaluation**: each NMS survivor is evaluated for filter
   reasons. `application_evaluated = nms_output`.
   - `degenerate_box` — non-positive source width or height.
   - `below_threshold` — raw confidence `< acceptance_confidence`.
   - `below_min_size` — either source box side `< min_size_px`.
   - `class_filtered` — allowlist/denylist excludes the raw class.
5. **Accepted vs filtered**: survivors with no reasons are accepted; any
   survivor with one or more reasons is placed in `filtered_detections` with
   all reasons preserved.
6. **Truncation**: if accepted exceeds `max_detections`, the overflow is moved
   to filtered with `truncated_by_max_detections` (preserving any other
   reasons), `truncated` counts them, and `application_filtered` includes them.
7. `counts.candidates = nms_output = accepted + filtered`.

Invariants verified:

- `model_candidates >= nms_output`
- `application_accepted = counts.total = len(detections)`
- `application_filtered = counts.filtered = len(filtered_detections)`
- `filtered_by_reason` counts every reason occurrence (including multiple
  reasons on one item)
- `counts.person` counts accepted items whose raw class is `person` only.

Deterministic ordering and IDs:

- Survivors are sorted by `(-round(confidence, 4), class_id,
  round(source_x_min, 2), round(source_y_min, 2), round(source_x_max, 2),
  round(source_y_max, 2))`.
- Accepted items come first, then filtered items, each in that sorted order.
- IDs are assigned contiguously as `det_0001` … `det_000N` over accepted then
  filtered items; ordering is stable across repeated inference and after
  detector reset/re-verification.

Observed real-fixture example — `prod_multi_person_group.jpg` (1536×1024):

- `counts`: total 4, person 3, candidates 7, filtered 3, truncated 0,
  `by_group {person: 3, other: 1}`.
- `accounting`: raw slots 3549, below floor 3501, model candidates 48,
  nms input 48, nms output 7, nms suppressed 41, accepted 4, filtered 3,
  `filtered_by_reason {below_threshold: 3}`.
- Accepted items: three `person` detections (0.9121, 0.9028, 0.8921) and one
  `other` detection (`class: "tie"`, 0.4696). The three filtered items are
  `tie` candidates at 0.1461, 0.0897 and 0.0549 (`below_threshold`).
- `classification.person` reported `count: 3`, source `yolo`,
  `count_status: ok` — accepted person detections only.

Other fixture observations:

- `prod_outdoor_environment.jpg`: accepted 3 — `dog` (0.9173, animal),
  `car` (0.8892, vehicle), `bicycle` (0.814, vehicle); 2 filtered
  `below_threshold`.
- `prod_indoor_environment.jpg`: accepted 12 — 6 furniture and 6 other
  (`potted plant`, `vase`), with 12 filtered `below_threshold`.
- `prod_wide_shot_distant_people.jpg`: accepted 0; one `person` candidate at
  confidence 0.1507 was preserved in `filtered_detections` as `below_threshold`.
  This is the documented small/distant-object limitation, not proof that no
  person is present.

## 8. Engine, classification and health compatibility

- Stage order and M2 evidence sections are unchanged. `preprocessing`,
  `quality`, `colors`, `asset_role`, `classification`, `spatial`, `engine` and
  `detections` are all present on success.
- `CV_PIPELINE_VERSION` default is now `1.1`.
- `engine.modules.yolo` reports the detection stage outcome using the legacy
  key; `/api/health` keeps the original 7 module string keys and values
  compatible (`opencv`, `yolo`, `segmentation`, `ocr`, `mediapipe`,
  `classification`, `depth`).
- Registry `yolo` entry reports status/availability/verified/model id/
  model_version/runtime version/license/source/sha256/coordinate_space/
  class_coverage/identity_scope/six checks/failure reasons. Only verified
  modules report `ready`.
- `capabilities.object_detection` exposes the implemented model metadata and
  coordinate/identity fields; segmentation, depth, tracking and embeddings
  remain disabled/planned.
- `classification.person` derives only from accepted `detections.counts.person`
  when detection status is `ok`; otherwise count stays null with provenance
  status. `classification` and `asset_role` behavior is otherwise unchanged.
- `spatial.geometry` adds `detection_id` to regions as an additive field; its
  legacy coordinate semantics are unchanged.
- Keyless chat local reply builds the objects fact from `counts.total` and
  `counts.person` only.
- `/api/health` exposes provenance under module details/capabilities and does
  not include `GEMINI_API_KEY` or any `api_key` value.

## 9. Graceful degradation and failure isolation

Verified scenarios in `check_detection.py` with real pipeline runs:

- Missing artifact: status `unavailable`, code `detector_artifact_missing`,
  pipeline `evidence.status == "ok"`, quality/colors/preprocessing/asset_role/
  classification preserved, `classification.person.count is None`,
  spatial regions empty.
- Size mismatch: status `failed`, code `detector_artifact_size_mismatch`.
- Same-size corrupt artifact (last byte flipped): status `failed`, code
  `detector_artifact_checksum_mismatch`; recovery after restore returns
  ready/ok.
- Runtime import failure: status `unavailable`, code
  `detector_runtime_unavailable`.
- Initialization failure (fake ONNX Runtime): status `failed`, code
  `detector_init_failed`.
- Warmup failure / invalid output shape: status `failed`, code
  `detector_warmup_failed`.
- Postprocessing exception: status `failed`, code `detector_inference_failed`.
- Detector call exception: status `failed`, code `detector_exception`.
- Disabled via config: status `disabled`, zero counts, isolated from rest of
  pipeline.
- Invalid image, geometry or channels: structured failed result with
  `detector_invalid_image` / `detector_invalid_geometry`.
- Artifact bytes are never modified by any test or failure path.

## 10. Tests executed and actual results

All commands below were executed on 2026-12-20 against the running Compose
stack unless noted. M2/Project checks ran unchanged as regression; no Gemini
model calls were made. `check_cv.py` intentionally skipped its optional model
reply because an API key is configured and `--chat` was not passed.

| Command (inside backend container unless noted) | Result |
| --- | --- |
| `python scripts/check_detection.py` (direct, real ONNX inference) | **432 PASS, 0 FAIL, 0 SKIP** — All detection checks passed |
| `python scripts/check_detection.py --base-url http://127.0.0.1:8000` | **460 PASS, 0 FAIL, 0 SKIP** — All detection checks passed |
| `python scripts/check_cv_foundation.py` | **35 PASS, 0 FAIL, 0 SKIP** — exit 0 |
| `python scripts/check_cv_foundation.py --base-url http://127.0.0.1:8000` | **39 PASS, 0 FAIL, 0 SKIP** — exit 0 |
| `python scripts/check_classification.py` | **111 PASS, 0 FAIL, 0 SKIP** — exit 0 |
| `python scripts/check_classification.py --base-url http://127.0.0.1:8000` | **119 PASS, 0 FAIL, 0 SKIP** — exit 0 |
| `python scripts/check_cv.py --base-url http://127.0.0.1:8000` | **11 PASS, 0 FAIL, 1 intentional SKIP** (optional model reply; API key configured, `--chat` not passed) — exit 0 |
| `python scripts/check_batch.py --base-url http://127.0.0.1:8000` | **18 PASS, 0 FAIL, 0 SKIP** — exit 0 |
| `backend/.venv/Scripts/python.exe backend/scripts/check_projects.py` (host, isolated SQLite) | **18 PASS, 0 FAIL** |
| `docker compose run --rm --no-deps -T backend python scripts/check_projects.py --postgres` | **18 PASS, 0 FAIL** |

Command form used in Git Bash for container scripts:

```bash
docker compose exec -T backend sh -c \
  'export PYTHONPATH=/app && python scripts/check_detection.py'
```

`check_detection.py` coverage includes:

- Readiness artifact size/checksum/runtime/providers/six checks and readiness
  caching.
- Taxonomy COCO-80 order, unknown ID rejection, group mapping, 83-key coverage.
- Live pipeline analysis of all eight fixtures in
  `backend/scripts/fixtures/detection/`, including M2 section preservation,
  pipeline version 1.1, coordinate validation, identity/limitation notes,
  class-coverage unsupported entries, accepted/filtered semantics, accounting
  reconciliation and deterministic IDs/order.
- Multi-object fixture, filtered reason preservation, outdoor/indoor groups,
  wide-shot unconfirmed distant people, repeated inference stability and
  stability after detector reset/re-verify.
- EXIF orientation mapping and 3000×2000 downscale mapping.
- Confidence filtering (`0.99`), minimum-size filtering (`16` → `10000`),
  combined reasons, class allowlist and denylist, max-detection truncation
  (`2`), candidate floor patch (`0.2`), NMS accounting and a direct
  `_class_aware_nms` helper test.
- Asset-role context separation (classification/detection stable keys and
  quality unchanged across role context).
- All failure-isolation and recovery scenarios above.
- Registry contract, legacy 7 modules, pipeline 1.1/device, capabilities,
  M4/M6/M7 out of scope.
- HTTP checks: `/api/health` compatibility and provenance (no API key leak),
  Query session creation, fixture upload, analysis polling, persisted
  evidence validation, single-asset analysis retrieval, session cleanup
  (204/404).

## 11. Limitations

- The fixture set contains only eight detection images; these results validate
  contract behavior and model integration, not general real-world detection
  accuracy. Broader validation remains follow-up work.
- Small, distant, blurry or heavily occluded objects (including people) can be
  missed at the 416×416 model input or by `CV_DETECTION_MIN_SIZE_PX`; missing
  detections are not proof of absence. The wide-shot fixture demonstrates this
  with zero accepted detections and a filtered 0.1507 person candidate.
- Door, window and building detection are explicitly unsupported because
  COCO-80 lacks those classes; no unrelated class is mislabeled to cover them.
- YOLOX release asset `0.1.1rc0` has no separate LICENSE file. Repository
  license is Apache-2.0; verify exact weight provenance before commercial
  deployment.
- Running container used runtime-local ONNX Runtime 1.20.1; the backend image
  was not rebuilt in this milestone. `requirements-detection.txt` and
  Dockerfile changes cover future reproducible rebuilds.
- `check_cv.py` optional chat model-reply check was skipped (no external API
  call made).
- No detection APIs, persistence schema changes, frontend overlays, M3.4/M3.5
  features were implemented in M3.2 by design.

## 12. M3.3 persistent detection evidence, APIs and traceability

M3.3 keeps the M3.2 detector contract above unchanged and adds durable,
queryable persistence for per-asset detection runs plus read APIs and a compact
Studio panel. The persisted evidence schema version is
`m3.3-detection-evidence.v1` (`DETECTION_EVIDENCE_SCHEMA_VERSION`). Detection
evidence describes visible objects only; it is not character identity, not a
QA verdict, and missing detections are not proof of absence.

### 12.1 Database structure (Alembic `0003_detection_evidence`)

Two additive tables were added (`backend/app/models.py`, migration
`backend/alembic/versions/0003_detection_evidence.py`). Both migrations and
startup schema creation are inspection-guarded and safe on existing PostgreSQL
databases; no existing table, row or legacy evidence column is rewritten.

`detection_runs` — one immutable run per analysis attempt:

- Identity and ownership: `id` (unique 12-char run ID), `schema_version`,
  `scope` (`query` or `batch`), `session_id` FK → `sessions.id` ON DELETE
  CASCADE (query), `batch_id` FK → `batches.id` ON DELETE CASCADE (batch),
  `asset_id`, `job_id`, `job_attempt`.
- Run state: `status` (`ok`, `disabled`, `skipped`, `unavailable`, `failed`),
  `pipeline_version`, `model_id`, `model_version`, `model_name`,
  `artifact_sha256`, `device`, `duration_ms`, `created_at`, `updated_at`,
  `error`, `error_code`, `note`.
- Evidence metadata (JSON stored as Text per project convention): `counts_json`,
  `accounting_json`, `thresholds_json`, `preprocessing_json`,
  `provenance_json`, `readiness_json`, `class_coverage_json`, plus coordinate
  contract fields `coordinate_space`, `canonical_coordinate_space`,
  `bbox_format_json`, `coordinate_note`, `detection_id_scheme`,
  `identity_scope`, `limitations_json`.
- Indexes: `idx_detection_runs_asset (scope, asset_id, seq)`,
  `idx_detection_runs_session (session_id, asset_id)`,
  `idx_detection_runs_batch (batch_id, asset_id)`,
  `idx_detection_runs_status (status)`, and unique
  `uq_detection_runs_attempt (scope, asset_id, job_id, job_attempt)`.
  The unique attempt key makes saving the same processing attempt idempotent
  and prevents accidental duplicate runs on retries.

`detection_objects` — accepted and filtered candidates for one run:

- Identity: `id` (unique 12-char record ID), `detection_run_id` FK →
  `detection_runs.id` ON DELETE CASCADE, `asset_id`, `detection_id`
  (detector-generated ID such as `det_0001`), `decision` (`accepted` or
  `filtered`), `filter_reasons_json`.
- Detection facts: `class_name`, `class_id`, `category_group`, `confidence`,
  coordinates `bbox_json`, `bbox_pixels_json` (analysis pixels),
  `bbox_normalized_json`, `bbox_source_pixels_json` (original image pixels),
  `centroid_source_pixels_json`, `centroid_normalized_json`, `area_ratio`,
  `image_width`, `image_height`, `created_at`.
- Indexes: `idx_detection_objects_run (detection_run_id, decision, seq)`,
  `idx_detection_objects_asset (asset_id, decision)`, and unique
  `uq_detection_objects_run_detection (detection_run_id, detection_id)`.
- No tensors, images or large binary payloads are stored; only bounded JSON
  metadata and coordinates. On PostgreSQL the Text JSON columns are queryable
  with `::jsonb` (verified in tests).

### 12.2 Run lifecycle and integration

- **Query (`scope="query"`):** after the existing CV engine analyzes an image in
  the worker, the detection payload is persisted as a run and objects attached
  to the session and asset. Existing `asset_analyses` evidence, analysis
  status/error, prompt, chat and `/analyses` behavior are unchanged. Uploading
  a replacement asset, deleting one analysis, deleting an image or deleting a
  session removes the corresponding detection history.
- **Batch (`scope="batch"`):** every image asset (mastershot or reference
  images) processed by the queue persists its own run with the batch and asset
  IDs and the processing job ID/attempt. Non-image assets keep honest empty
  detection history (no runs). One failed asset records a failed run without
  corrupting sibling assets; later jobs continue independently. Existing batch
  jobs, retry, `document_meta`, visual evidence, scenes and prompt behavior are
  unchanged. Removing/replacing an asset or deleting a batch removes its runs.
- **Reprocessing and history:** a Query manual re-analysis creates a new job and
  therefore a new run. A Batch retry reuses the job ID with the next attempt
  number and creates a new run. Previous runs are never overwritten and remain
  retrievable newest-first. Running the same job attempt twice returns the
  existing run (idempotent) instead of inserting duplicates.
- **Failure and degradation:** detector exception, disabled CV (`disabled`,
  `cv_disabled`), missing evidence (`failed`, `detection_evidence_missing`) and
  pre-detection analysis failures (`failed`, `analysis_failed`) are persisted
  honestly with empty objects and error details — a failed run is never
  reported as `ok`. When the detector stage raises inside the engine, the other
  CV stages (quality, colors, classification, etc.) still complete and legacy
  Query analysis remains usable.
- **Transactions:** a run and all its objects insert in one transaction with a
  flush ordering between parent and children; an object insert failure rolls
  back the whole run. Ownership (`session_id`/`batch_id` vs `asset_id`) is
  validated in the store inside the same transaction as insert and lookup.

### 12.3 API routes

Query session (canonical existing convention; `/assets/{asset_id}/...` is also
accepted as an alias for the two detection routes):

| Route | Purpose |
| --- | --- |
| `GET /api/sessions/{session_id}/images/{asset_id}/detections?run_id=` | Selected or latest run with accepted detections, filtered candidates, counts, accounting and provenance |
| `GET /api/sessions/{session_id}/images/{asset_id}/detection-runs?limit=&offset=` | Newest-first run summaries (`is_latest`, `latest_run_id`, `total`) |
| `GET /api/sessions/{session_id}/images/{asset_id}/detection-runs/{run_id}` | One historical or latest run with its objects |

Aliases: `GET /api/sessions/{session_id}/assets/{asset_id}/detections` and
`GET /api/sessions/{session_id}/assets/{asset_id}/detection-runs/{run_id}`.

Batch session (exact M3.3 paths):

| Route | Purpose |
| --- | --- |
| `GET /api/batches/{batch_id}/assets/{asset_id}/detections?run_id=` | Selected or latest run plus objects and provenance |
| `GET /api/batches/{batch_id}/assets/{asset_id}/detection-runs?limit=&offset=` | Newest-first run summaries |
| `GET /api/batches/{batch_id}/assets/{asset_id}/detection-runs/{run_id}` | One run with its objects |

Ownership and errors are consistent across both scopes: missing session/batch,
asset not in that parent, run ID not belonging to that asset/parent, or no
evidence yet return 404 with specific messages (`Session not found or expired.`,
`Batch not found.`, `Image not found in this session.`, `Asset not found in
this batch.`, `Detection run not found for this image.` / `... for this asset.`,
`No detection evidence for this image/asset yet.`). Guessed IDs from another
session, batch or asset are rejected. An `ok` run with zero accepted objects
returns 200 with `detections: []` and zero counts.

Abbreviated response shape (`...` marks elided values):

```json
{
  "schema_version": "m3.3-detection-evidence.v1",
  "scope": "query",
  "session_id": "…", "batch_id": null,
  "asset_id": "…",
  "selected_run_id": "…", "latest_run_id": "…",
  "run": {
    "id": "…", "status": "ok", "pipeline_version": "1.1",
    "model": "yolox-nano-onnx-0.1.1rc0", "model_id": "yolox-nano-onnx-0.1.1rc0",
    "model_version": "0.1.1rc0", "artifact_sha256": "…",
    "job_id": "…", "job_attempt": 1, "duration_ms": 123,
    "counts": {"total": 4, "person": 3, "candidates": 7, "filtered": 3,
               "truncated": 0, "by_group": {"person": 3, "other": 1}},
    "accounting": {"nms_output": 7, "application_accepted": 4,
                   "application_filtered": 3, "…": "…"},
    "thresholds": {"acceptance_confidence": 0.25, "…": "…"},
    "preprocessing": {"…": "…"},
    "model_provenance": {"id": "yolox-nano-onnx-0.1.1rc0", "sha256": "…", "readiness": "ready", "…": "…"},
    "readiness": {"status": "ready", "checks": {"…": "…"}},
    "coordinate_space": "analysis_pixels",
    "canonical_coordinate_space": "source_image_pixels",
    "bbox_format": ["x_min", "y_min", "x_max", "y_max"],
    "created_at": "2026-12-21T…", "updated_at": "2026-12-21T…"
  },
  "detections": [
    {
      "id": "…", "run_id": "…", "detection_id": "det_0001",
      "asset_id": "…", "session_id": "…", "batch_id": null,
      "scope": "query", "schema_version": "m3.3-detection-evidence.v1",
      "status": "ok", "decision": "accepted",
      "class": "person", "class_name": "person", "class_id": 0,
      "category_group": "person", "confidence": 0.87,
      "bbox": {"x_min": "…", "y_min": "…", "x_max": "…", "y_max": "…"},
      "bbox_pixels": {"x_min": "…", "y_min": "…", "x_max": "…", "y_max": "…"},
      "bbox_normalized": {"x_min": 0.4191, "y_min": 0.1068, "x_max": 0.5641, "y_max": 0.9111},
      "bbox_source_pixels": [643.72, 109.38, 866.48, 932.97],
      "centroid_source_pixels": [755.1, 521.18],
      "centroid_normalized": {"x": 0.4916, "y": 0.5090},
      "area_ratio": 0.1166, "image_width": 1536, "image_height": 1024,
      "pipeline_version": "1.1", "model_id": "yolox-nano-onnx-0.1.1rc0",
      "model_version": "0.1.1rc0", "model_name": "YOLOX-Nano ONNX (416x416, COCO-80)",
      "preprocessing": {"…": "…"}, "model_provenance": {"…": "…"},
      "readiness": {"…": "…"}, "error": null, "error_code": null,
      "created_at": "2026-12-21T…"
    }
  ],
  "filtered_detections": []
}
```

Run list items contain the run metadata (`id`, `status`, model/pipeline/device,
`job_id`, `job_attempt`, `counts`, `accounting`, `readiness`, `error`,
`error_code`, `created_at`, `is_latest`). `detections` returns only accepted
objects and `filtered_detections` only filtered candidates; each object keeps
the detector-generated `detection_id`, original `class`/`class_name`, geometry
and provenance.

### 12.4 Frontend

`frontend/src/components/DetectionEvidence.jsx` is a compact panel embedded in
the existing Query `AnalysisPanel` (green/`sage` accent) and in Batch image
asset rows in `BatchStudio` (amber accent). It loads the latest run lazily and
shows: run status, model ID/name/version, pipeline/device, accepted/person and
by-group counts, filtered count, acceptance threshold, run timestamp, job
attempt and error/error code for non-ok runs. When multiple runs exist a
selector switches to the read-only historical run detail. An expandable
"Inspect detections" list shows accepted items and filtered candidates with
detection ID, class/group, confidence, source-pixel bbox, area ratio and filter
reasons. No overlay is drawn and Studio/Dashboard/session navigation and color
schemes are unchanged. Non-image batch assets and assets without a run show an
honest empty state.

### 12.5 Migration and verification

- Migration is additive revision `0003_detection_evidence` (down revision
  `0002_batch_sessions`). The backend applies `alembic upgrade head` on startup;
  manual application inside the backend container:
  ```bash
  docker compose exec -T backend sh -c \
    'export DATABASE_URL="postgresql+psycopg://${POSTGRES_USER:-imgqa_user}:${POSTGRES_PASSWORD}@${POSTGRES_HOST:-db}:${POSTGRES_PORT:-5432}/${POSTGRES_DB:-imgqa}"; alembic upgrade head'
  ```
  Do not reset/recreate databases or use destructive Docker volume commands;
  existing rows and the SQLite database remain untouched. Downgrade is an
  intentional no-op to avoid dropping evidence.
- Dedicated checks: `backend/scripts/check_detection_persistence.py`
  (isolated SQLite + worker flows; `--postgres` for real PostgreSQL; `--base-url`
  for HTTP Query/Batch). Actual results on 2026-12-21 against Compose PostgreSQL:
  - `python scripts/check_detection_persistence.py` direct: **48 PASS, 0 FAIL,
    0 SKIP**.
  - `python scripts/check_detection_persistence.py --postgres --base-url http://127.0.0.1:8000`:
    **130 PASS, 0 FAIL, 0 SKIP** (covers migration/tables/indexes/FKs, run and
    object mapping, ownership, hierarchy/history, idempotency, rollback,
    concurrency, cleanup/cascade, honest failure/disabled/empty runs, PostgreSQL
    FK enforcement and JSON query, SQLite worker Query/Batch isolation/retry,
    HTTP Query upload/analyze/re-analyze/history/errors/cleanup and HTTP Batch
    multi-image/retry/ownership/cleanup). No existing test assertions were
    modified.
  - Physical PostgreSQL container restart check: a persisted Query run
    (`7feb9fc5c6f5`, 4 accepted/3 filtered) remained readable by run ID after
    `docker compose restart db`, and a post-restart re-analysis created a second
    run while the first stayed retrievable (cleanup 204).
  - Existing regressions re-run with no failures: `check_detection.py` direct
    432 PASS / HTTP 460 PASS; `check_classification.py` direct 111 PASS / HTTP
    119 PASS; `check_cv_foundation.py` direct 35 PASS / HTTP 39 PASS;
    `check_cv.py --base-url` 11 PASS + 1 intentional SKIP (optional model reply);
    `check_batch.py --base-url` 18 PASS; `check_projects.py` SQLite 18 PASS and
    `--postgres` 18 PASS; legacy `check_persistence.py` 13 PASS.
  - Frontend `npm run build` passed (54 modules). Browser check against the
    Vite dev server (`/studio/:id`, `/batches/:id`) with real backend data:
    the Query panel showed `ok`, YOLOX-Nano/provenance, 4 accepted / 3 person /
    other 1 / 3 filtered, threshold, timestamp/attempt, green `sage` status,
    switched the history selector between two runs and expanded the inspector
    with 4 accepted objects plus 3 filtered candidates; the Batch image panel
    used the amber border (`rgb(233, 161, 59, 0.45)`) and its inspector listed
    accepted objects and 3 filtered candidates with `below_threshold`. The test
    session/batch were deleted (204).
- Known limits: no bounding-box overlay or image annotation UI; no cross-image
  tracking/identity; detection run queries are per asset (no cross-asset search
  endpoint), and historical runs are retained until the asset/session/batch is
  deleted or replaced.
