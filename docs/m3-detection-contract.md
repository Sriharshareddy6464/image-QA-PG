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
