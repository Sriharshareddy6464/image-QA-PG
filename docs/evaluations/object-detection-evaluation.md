# Object detection evaluation (M3.1)

This document records the M3.1 evaluation of local ONNX object-detection
candidates for the M3 plan (`docs/milestones/m3-implementation-plan.md`). M3.1 is an
evaluation and selection stage only:

- No detection engine, evidence contract, health endpoint, Project/Query/Batch
  code, M2 classification semantics or frontend code was changed.
- No model weights are downloaded during inference. Weights are obtained only
  through the explicit, checksum-pinned `backend/scripts/download_detection_model.py`
  provisioning script.
- No segmentation, tracking, embeddings, depth estimation, identity or face
  recognition was added.
- The detector is **not integrated yet**. Implementation of the detection
  engine (M3.2+) waits for approval of this evaluation and recommendation.

The fixture set is small, internally generated/annotated and intended for
candidate comparison, coordinate validation and regression checks. The numbers
below are descriptive results on this fixture set only and must not be read as
general real-world detection accuracy.

## 1. Environment and reproducible commands

Evaluation was executed inside the running backend container
(`imgqa-backend-1`, `python:3.11.9-slim-bookworm`) on CPU only.

| Item | Value |
| --- | --- |
| Host / platform | Linux 6.6.114.1-microsoft-standard-WSL2 x86_64 glibc2.36 |
| CPU | AMD Ryzen 7 7840HS w/ Radeon 780M Graphics, 16 logical CPUs visible |
| Python | 3.11.9 |
| ONNX Runtime | 1.20.1 (`CPUExecutionProvider`, `intra_op_threads=1`, `inter_op_threads=1`, graph optimization `ORT_ENABLE_ALL`) |
| OpenCV | 4.10.0 |
| NumPy | 2.2.1 |
| Extra Python packages installed for M3.1 | none; no Ultralytics, torch, PIL, onnx or YOLOX package is installed |

Scripts and fixtures are baked into the backend image rather than bind-mounted,
so the working copies were copied into the running container before execution:

```bash
cd C:/Users/Sriharsha/Clients/fastpace/img-qa
docker compose cp backend/scripts/. backend:/app/scripts/

# Verify/download pinned candidate artifacts (explicit provisioning only)
docker compose exec -T backend sh -c \
  'export PYTHONPATH=/app && python scripts/download_detection_model.py'

# Full benchmark: one isolated subprocess per candidate, 3 repeats per fixture
docker compose exec -T backend sh -c \
  'export PYTHONPATH=/app && python scripts/benchmark_detection.py --repeats 3'

# Copy the generated report out of the container (report and models are gitignored)
docker compose cp backend:/app/.data/eval/detection_benchmark_report.json \
  backend/.data/eval/detection_benchmark_report.json
```

The downloader was also verified to skip all six artifacts as `already verified`
without network downloads. The benchmark report records
`weights_downloaded_during_inference: false`.

Generated report: `backend/.data/eval/detection_benchmark_report.json`
(gitignored; not committed). Candidate weights:
`backend/.data/models/candidates/detection/` in the container
(`/app/.data/models/candidates/detection`, persisted by the existing
`./backend/.data:/app/.data` bind mount, gitignored).

## 2. Fixture set, provenance and annotation methodology

The manifest is `backend/scripts/fixtures/detection/manifest.json`
(`fixture_set_version: m3.1-detection-eval-v1`) and full source/annotation
details are in `backend/scripts/fixtures/detection/SOURCES.md`.

### Production-style generated fixtures (8)

All eight `prod_*.jpg` images were generated for this evaluation with the Qoder
ImageGen tool on 2026-12-20 from text prompts, then converted from the
generated PNG to JPEG quality 92 with no crop or resize. Original generated
PNGs remain inside the repository under `docs/sample-images/` and are named in
`SOURCES.md`. They contain no third-party source imagery.

| Fixture | Dimensions | Expected objects (scored) | Tags / purpose |
| --- | --- | --- | --- |
| `prod_multi_person_group.jpg` | 1536x1024 | 3 `person` | Multi-person full-body studio group |
| `prod_ots_composition.jpg` | 1536x1024 | 2 `person` (clipped), 1 `potted plant` | Over-the-shoulder framing, clipped foreground/background people, small background object |
| `prod_occluded_person.jpg` | 1536x1024 | 2 `person` (partially occluded) | People behind crates/counter; visible extents only |
| `prod_wide_shot_distant_people.jpg` | 1792x1024 | 4 `person` (3 small/distant, 1 foreground), 1 `car` (small) | Wide shot, small/distant people and objects, non-square 16:9-style |
| `prod_character_sheet_panel.jpg` | 1536x1024 | 4 `person` figures | Four turnaround panels of one fictional character; repeated figure, not a unique-character count or identity |
| `prod_photoreal_cgi_still.jpg` | 1536x1024 | 1 `person`, 1 `car` | Photorealistic CGI look, rain/reflections |
| `prod_indoor_environment.jpg` | 1536x1024 | 1 `couch`, 4 `chair`, 1 `dining table`, 5 `potted plant` | No people; indoor furniture and plants |
| `prod_outdoor_environment.jpg` | 1536x1024 | 1 `car` (boundary-touch left), 1 `dog`, 1 `bicycle` | No people; outdoor street; buildings present but `building` unsupported |

### Legacy M2 fixtures reused (7)

These files live in `backend/scripts/fixtures/classification/` with original
authors, licenses and source URLs recorded in
`backend/scripts/fixtures/classification/SOURCES.md` and repeated in
`backend/scripts/fixtures/detection/SOURCES.md`.

| Fixture | Dimensions | Scored? | Expected objects | Notes |
| --- | --- | --- | --- | --- |
| `photo_person_portrait.jpg` (Dmitry Makeev, CC BY-SA 4.0) | 425x640 | yes | 1 `person` (clipped/close-up) | Portrait orientation |
| `document_text_page.png` (repository OpenCV render) | 760x1000 | yes | none | Negative fixture |
| `illustration_landscape_painting.jpg` (Lars Hertervig, public domain) | 640x419 | yes | none | Negative illustration fixture |
| `photo_architecture_taj_mahal.jpg` (Yann / King of Hearts, CC BY-SA 3.0) | 640x443 | yes | none for supported COCO classes | Building present; `building` unsupported, not mapped from another class; any prediction counts as false positive |
| `photo_landscape_matterhorn.jpg` (Haw777, CC0) | 640x480 | yes | none | Negative landscape fixture |
| `photo_indoor_living_room.jpg` (Vyacheslav Argenberg, CC BY 4.0) | 640x427 | no (qualitative) | not exhaustively annotated | Dense furniture showroom; reported qualitatively only |
| `photo_night_chateau_frontenac.jpg` (Wikimedia Commons contributor, CC0) | 640x410 | no (qualitative) | not exhaustively annotated | Night architecture scene; reported qualitatively only |

Total: 15 fixtures processed, 13 scored (8 production + 5 legacy) and 2
qualitative-only. Scored ground truth totals 34 expected objects, including 17
`person` instances.

### Annotation methodology

- Single evaluator, not independent double annotation.
- Expected boxes were estimated manually from 5% and 10% coordinate-grid
  overlays rendered on 2026-12-20.
- Boxes are stored normalized in `manifest.json` as
  `bbox_norm = [x_min, y_min, x_max, y_max]` in decoded, orientation-corrected
  image space.
- Boxes describe the **visible extent** of each annotated instance in the
  actual frame (clipped/occluded cases are not extrapolated to an inferred full
  body).
- Sub-50 px distant figures are approximate to roughly ±0.005 normalized per
  edge.
- Prominent instances of supported COCO classes are annotated for scored
  production fixtures. Very small or ambiguous background instances may be
  omitted; model predictions on omitted instances count as false positives.
- Door, window and building are not supported by any evaluated candidate's
  COCO-80 taxonomy and are recorded as unsupported, never mapped from unrelated
  classes.

## 3. Candidates, preprocessing, decoding and scoring semantics

All four candidates run through ONNX Runtime `CPUExecutionProvider` with
adapters in `backend/scripts/benchmark_detection.py`. No Ultralytics or Megvii
Python package is used.

| Candidate | Artifact / size | Input and preprocessing | Raw output and score semantics | NMS |
| --- | --- | --- | --- | --- |
| `yolox_nano` (YOLOX-Nano, 416) | `yolox_nano.onnx`, 3.66 MB | `images [1,3,416,416]`, BGR, top-left pad 114, resize to 416x416, raw float32 0–255 (no mean/std) | `[1,3549,85]`; grid 52²+26²+13² for strides 8/16/32; score = objectness × best class probability | No NMS/top-k inside graph; class-aware NMS 0.45 applied outside graph |
| `yolox_tiny` (YOLOX-Tiny, 416) | `yolox_tiny.onnx`, 20.22 MB | Same as YOLOX-Nano | `[1,3549,85]`; same grid and objectness×class score semantics | Same external class-aware NMS 0.45 |
| `yolov8n` (YOLOv8n, 640) | `yolov8n.onnx`, 12.83 MB | `images [1,3,640,640]`, RGB, /255, centered pad 114 letterbox | `[1,84,8400]`; transposed to `[8400,84]` = cxcywh + 80 class probabilities; no separate objectness | No NMS/top-k inside graph; class-aware NMS 0.45 applied outside graph |
| `detr_resnet50_quantized` (DETR ResNet-50 quantized) | `detr_resnet50_quantized.onnx`, 43.10 MB + 2 config JSON files | `pixel_values [1,3,H,W]` dynamic, shortest edge 800 / longest edge 1333 (no upscale when min edge already ≥800), /255 + ImageNet mean/std, `pixel_mask [1,64,64]` all ones for single unpadded image | `logits [1,100,92]`, `pred_boxes [1,100,4]`; score = softmax over all 92 logits including trailing no-object, then max over the first 91 object/gap labels (HF `DetrImageProcessor.post_process_object_detection` semantics) | Architecturally NMS-free; external class-aware NMS 0.45 applied for comparable accounting |

Notes:

- YOLOX release assets were empirically validated to require unnormalized
  0–255 float input with BGR channel order; using mean/std or RGB produced
  incorrect behaviour. The adapter matches the official main-branch ONNX
  Runtime preprocessing.
- DETR's 92 logits contain 91 label positions from its COCO-91 config layout
  (the 80 COCO classes plus 11 gap/unsupported labels such as N/A, street
  sign, hat, shoe, eye glasses, plate, mirror, window, desk, door, blender).
  Only names in the COCO-80 supported set are accepted by the application;
  gap labels such as `window` and `door` are treated as unsupported, never
  remapped. An early sigmoid interpretation ignored the no-object logit and
  produced large numbers of duplicate/false-positive detections; the final
  results use the documented softmax-over-92 semantics.
- Evaluation thresholds: acceptance confidence 0.25, candidate floor 0.05,
  NMS IoU 0.45, minimum accepted box size 16 px (source pixel space), max
  detections 80, matching IoU 0.50 (one-to-one, same class).

## 4. Model artifacts, checksums and provenance

All files were downloaded once by `download_detection_model.py`, which verifies
exact byte size and SHA-256 before atomically moving `.part` to the target
path. Actual sizes and SHA-256 values matched the expected values for all
artifacts in the final run.

| Artifact | Bytes | SHA-256 | Source URL | License assessment |
| --- | ---: | --- | --- | --- |
| `yolox_nano.onnx` | 3,659,407 | `c789161ed43c8269fcd4e67c67eeeb4e80c622da2eb296a20bc6007bd18a0b7d` | `https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_nano.onnx` | Apache-2.0 (repository/release); see §5 |
| `yolox_tiny.onnx` | 20,219,662 | `427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7` | `https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_tiny.onnx` | Apache-2.0 (repository/release); see §5 |
| `yolov8n.onnx` | 12,834,838 | `65158dad735be799c2466fa15e260c09558080bd530b42a8d0c3d1b419afd8b5` | `https://huggingface.co/inference4j/yolov8n/resolve/main/model.onnx` | `agpl-3.0` model card; see §5 |
| `detr_resnet50_quantized.onnx` | 43,102,531 | `cae09a307ed9247da7e2ce8bcf81522a6817f1ea2e82b9c4dde59f5964b62b4f` | `https://huggingface.co/Xenova/detr-resnet-50/resolve/main/onnx/model_quantized.onnx` | Base Apache-2.0; conversion repo has no license field/root LICENSE; see §5 |
| `detr_config.json` | 4,812 | `2daaf8af0b4fe9d075fd728a6967b89a1084849d1b25de26338f97cd6ef41466` | `https://huggingface.co/Xenova/detr-resnet-50/resolve/main/config.json` | Same DETR conversion caveat |
| `detr_preprocessor_config.json` | 455 | `fd7b4c38d03d99e37f75eebba889e064db89fed8fd451139442d010a11f2dc5e` | `https://huggingface.co/Xenova/detr-resnet-50/resolve/main/preprocessor_config.json` | Same DETR conversion caveat |

Model specifics:

| Candidate | Framework/runtime | Version/source |
| --- | --- | --- |
| `yolox_nano`, `yolox_tiny` | ONNX Runtime 1.20.1 CPU (MIT package); model producer tag `torch-jit-export`; release `0.1.1rc0` | Megvii-BaseDetection/YOLOX GitHub release assets |
| `yolov8n` | ONNX Runtime 1.20.1 CPU; ONNX export of Ultralytics YOLOv8n from `inference4j/yolov8n` (Hugging Face), derived from `Kalray/yolov8` | Hugging Face model file above |
| `detr_resnet50_quantized` | ONNX Runtime 1.20.1 CPU; quantized ONNX conversion from `Xenova/detr-resnet-50` (Hugging Face); base `facebook/detr-resnet-50` | Hugging Face files above; dynamic input shape, static `pixel_mask [batch,64,64]` |

Both `yolox_*` models expose `images [1,3,416,416]` → `output [1,3549,85]`.
`yolov8n` exposes `images [1,3,640,640]` → `predictions [1,84,8400]`.
`detr_resnet50_quantized` exposes `pixel_values [batch,3,H,W]` and
`pixel_mask [batch,64,64]` → `logits [batch,100,92]` and `pred_boxes [batch,100,4]`.

## 5. License evaluation (package, weights, source, redistribution)

Licenses were evaluated separately for the runtime package, model weights,
upstream source/training data and redistribution obligations. This is an
engineering assessment, not legal advice; commercial deployment should have
final compliance review.

| Component | Package/runtime | Weights | Source/training | Redistribution and commercial implications |
| --- | --- | --- | --- | --- |
| ONNX Runtime 1.20.1 | MIT | n/a | Microsoft ONNX Runtime (MIT) | Permissive; retain copyright/license notice. No new detection-specific runtime package was installed. |
| YOLOX-Nano/Tiny | No YOLOX Python package used; ONNX Runtime only | Megvii-BaseDetection/YOLOX GitHub repository release assets (`0.1.1rc0`). Repository is Apache-2.0; treat release weights as covered by that repository license, but confirm with legal/upstream if strict provenance is required because release assets do not carry a separate license file | Megvii YOLOX code Apache-2.0; models trained on COCO 2017 (annotations CC BY 4.0; images have per-image Flickr licenses) | Permissive commercial use permitted under Apache-2.0 with license/NOTICE attribution and change notices; no network copyleft. Redistribution of the ONNX file or derived weights should include Apache-2.0 notice. Recommended license path for a proprietary product, subject to the weight-license confirmation note. |
| YOLOv8n (`inference4j/yolov8n`) | No Ultralytics Python package used; ONNX Runtime only | Hugging Face `inference4j/yolov8n` model card declares `license: agpl-3.0`; ONNX export of Ultralytics YOLOv8n (from `Kalray/yolov8`) | Ultralytics YOLOv8 code/weights are AGPL-3.0 | Strong copyleft with network-use source-disclosure obligations. Proprietary/commercial SaaS or distributed use generally requires AGPL compliance (releasing corresponding source under AGPL) or a commercial license from Ultralytics. Not recommended for a closed-source commercial deployment without explicit legal/commercial license sign-off. |
| DETR ResNet-50 quantized (`Xenova/detr-resnet-50`) | ONNX Runtime only | Quantized ONNX conversion in `Xenova/detr-resnet-50`; Hugging Face API declares no license field, README points to base model and the repo has no root LICENSE file. The base `facebook/detr-resnet-50` and `facebookresearch/detr` source are Apache-2.0, and quantization is a modification of that base, but the conversion repo does not explicitly state redistribution terms | Base DETR code/model Apache-2.0 (Facebook Research); converted/quantized weights provenance should be confirmed with the converter/upstream before redistribution | Likely Apache-2.0-compatible as a derivative of the Apache-2.0 base, but the missing explicit conversion-repo license creates ambiguity. Do not ship commercially until upstream/converter terms are confirmed in writing; if confirmed Apache-2.0, attribution/NOTICE obligations apply and no copyleft applies. |

**Open-vocabulary candidate (OWL-family):** not downloaded and not evaluated
in M3.1. No feasibility claim (latency, size, license or ONNX/runtime
compatibility) is made for it. This means `door`, `window` and `building`
remain unsupported by the evaluated candidates and require either an explicit
product scope decision or a separately approved open-vocabulary/custom model
evaluation with its own license and CPU gate before M3.2 commits to those
classes.

**License gate conclusion:** YOLOX-Nano/Tiny are the only evaluated candidates
with a clear permissive license path (Apache-2.0, with the release-weight
confirmation caveat). YOLOv8n's AGPL-3.0 and DETR's conversion-license
ambiguity are material blockers for a proprietary commercial deployment.

## 6. Runtime readiness verification

Readiness is not inferred from file existence. `benchmark_detection.py` runs
the following ordered checks for each candidate and reports
`readiness.verified_ready = true` only if all pass:

1. `artifact_exists`: every required artifact exists at the expected path.
2. `artifact_checksum`: exact byte size and SHA-256 match for every artifact.
3. `runtime_import`: ONNX Runtime imports and reports version/providers.
4. `model_initialized`: `InferenceSession` creation succeeds on
   `CPUExecutionProvider` with expected input/output metadata, and the adapter
   initializes.
5. `inference_success`: warmup pipeline on a real fixture runs end-to-end and
   returns finite outputs with expected shapes, producing accepted detections.

Useful `failure_reasons` strings are emitted while preserving existing health
response keys (this logic currently lives only in the evaluation script; no
health/app code was modified in M3.1).

Positive readiness results (all four candidates):

| Candidate | verified_ready | Checksum verify (ms) | Session init (ms) | Warmup pipeline (ms) | Warmup raw / accepted |
| --- | --- | ---: | ---: | ---: | --- |
| `yolox_nano` | true | 20.91 | 41.83 | 28.65 | 48 / 4 |
| `yolox_tiny` | true | 81.29 | 137.20 | 73.19 | 44 / 4 |
| `yolov8n` | true | 60.75 | 91.41 | 122.96 | 37 / 4 |
| `detr_resnet50_quantized` | true | 196.95 | 386.51 | 1453.73 | 3 / 3 |

Negative readiness probes (no download attempted in any probe):

| Probe | Result | Failure reason |
| --- | --- | --- |
| Missing artifact (`missing.onnx`) | `verified_ready=false`, stops before init | `artifact_missing:missing.onnx` |
| Checksum mismatch (`detr_preprocessor_config.json`, actual `fd7b4c38...` vs expected all zeros) | `verified_ready=false`, init not attempted | `artifact_checksum_mismatch:detr_preprocessor_config.json` |
| Corrupt model bytes with self-consistent synthetic SHA-256 (`453984a7...`) | Checksum passes, session init fails; no inference/ready reported | `model_initialized_failed:InvalidProtobuf` |

Existing backend health was checked and remains unchanged: `/api/health`
returns HTTP 200 with `computer_vision.modules` keys `opencv`, `yolo`,
`segmentation`, `classification`, `ocr`, `mediapipe`, `depth`; `yolo` remains
`unavailable` because no detection engine is integrated in M3.1.

## 7. Candidate accounting

Accounting separates what the model backend emitted from what NMS and
application filters retained. Totals cover all 15 processed fixtures (13
scored + 2 qualitative).

Definitions:

- **Backend raw slots**: prediction slots emitted by the ONNX graph per image
  before application/class collapsing: YOLOX 3,549 grid predictions per image
  (15 × 3,549 = 53,235); YOLOv8n 8,400 anchor predictions per image
  (15 × 8,400 = 126,000); DETR 100 object queries per image (15 × 100 = 1,500).
  None of the ONNX graphs contains built-in NMS/top-k.
- **Raw candidates above candidate floor (0.05)**: after taking the best class
  per slot/cell/anchor/query, candidates whose score is at or above 0.05.
  Slots below the floor are counted in `below_candidate_floor_not_enumerated`
  and are **not** enumerated or preserved in the result.
- **Backend-discarded candidates**: for YOLOX/YOLOv8/DETR, dense raw slots below
  the 0.05 floor are discarded by the evaluation adapter after parsing (and not
  available to NMS/application). For DETR, the architecture itself first
  collapses dense proposals to 100 object queries inside the graph; proposals
  beyond those 100 are not exposed by the backend at all. Additionally,
  YOLOX/YOLOv8 expose only the best class per slot in this adapter; other class
  scores on the same slot are not enumerated. Do not assume all low-confidence
  candidates are preserved.
- **Model-level NMS**: external class-aware NMS at IoU 0.45 applied to all raw
  candidates above the floor. DETR is architecturally NMS-free, but external
  NMS is applied for comparable accounting. Survivors = accepted + filtered.
- **Application accepted**: survivors passing acceptance confidence ≥0.25,
  positive box area after source mapping/clamping, supported COCO-80 class,
  minimum size 16 px in source pixel space, and max-detections cap 80.
- **Application filtered**: survivors rejected by application rules, with
  reasons retained (`below_threshold`, `below_min_size`, `unsupported_class`,
  `degenerate_box`, `truncated_by_max_detections`). No evaluated run hit the
  80-detection cap, so no `truncated_by_max_detections` occurred. No gap-class
  (`door`/`window`) survivor reached the application filter stage in this run,
  so `unsupported_class` did not appear in these totals.

| Candidate | Raw slots | Above floor (≥0.05) | Below floor not enumerated | NMS output | NMS suppressed | App accepted | App filtered | `below_threshold` reason | `below_min_size` reason |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `yolox_nano` | 53,235 | 694 | 52,541 | 118 | 576 | 39 | 79 | 77 | 9 |
| `yolox_tiny` | 53,235 | 723 | 52,512 | 113 | 610 | 40 | 73 | 71 | 6 |
| `yolov8n` | 126,000 | 648 | 125,352 | 100 | 548 | 43 | 57 | 55 | 11 |
| `detr_resnet50_quantized` | 1,500 | 402 | 1,098 | 266 | 136 | 102 | 164 | 109 | 103 |

Note: a detection can fail multiple rules (for example be both below
confidence threshold and below 16 px), so the two reason counts can overlap and
their sum can exceed the filtered total. Report totals satisfy
`application_accepted + application_filtered_total == model_level_nms_output_count`.

## 8. CPU latency and memory measurements

Methodology:

- Each candidate ran in its own isolated subprocess so peak RSS could be
  measured from Linux `/proc/self/status` (`VmHWM`) without cross-candidate
  contamination.
- Latency samples: 15 fixtures × 3 repeats = 45 samples per candidate.
- Latency scope: detector stage with image already decoded/prepared — includes
  model-input preprocessing, ONNX `session.run`, output decode, NMS,
  source-coordinate mapping and application filtering. Image file decode and
  `preprocess.prepare` are outside the timed detector stage.
- CPU-only, single intra/inter-op thread, same machine/container for all
  candidates. Timings are wall-clock milliseconds and vary with host load.

| Candidate | Median (ms) | Mean (ms) | p95 (ms) | Max (ms) | ONNX run median (ms) | ONNX run p95 (ms) | Baseline RSS (MB) | After model load RSS (MB) | Peak RSS `VmHWM` (MB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `yolox_nano` | 16.44 | 16.65 | 18.06 | 20.11 | 14.12 | 16.08 | 58.62 | 147.97 | 151.52 |
| `yolox_tiny` | 60.56 | 60.30 | 62.87 | 65.84 | 58.33 | 59.72 | 59.00 | 197.26 | 206.43 |
| `yolov8n` | 93.65 | 93.50 | 102.87 | 107.35 | 86.91 | 95.20 | 58.84 | 189.13 | 219.93 |
| `detr_resnet50_quantized` | 1075.25 | 1106.06 | 1303.14 | 1474.14 | 1056.08 | 1279.50 | 58.88 | 538.94 | 1117.88 |

Cold-start costs are in §6. YOLOX-Nano is roughly 3.7× faster than
YOLOX-Tiny, 5.7× faster than YOLOv8n and 65× faster than DETR-ResNet50
quantized, with the lowest peak RSS (151.52 MB). DETR peaks above 1.1 GB RSS
and takes over 1 second per image on this CPU, which is unsuitable for an
interactive per-image stage.

## 9. Fixture results and accuracy metrics

Metrics are computed only on the 13 scored fixtures: greedy one-to-one
same-class matching at IoU ≥ 0.50, deterministic ordering by confidence then
class/coordinates. `mAP50` is descriptive AP@0.5 averaged over classes present
in this small set and is not a general accuracy estimate.

### Overall detection metrics

| Candidate | View | GT | Detections scored | TP | FP | FN | Precision | Recall | mAP50 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `yolox_nano` | Application accepted | 34 | 34 | 28 | 6 | 6 | 0.8235 | 0.8235 | 0.9018 |
| `yolox_nano` | Model ≥0.25 (diagnostic) | 34 | 35 | 28 | 7 | 6 | 0.8000 | 0.8235 | 0.9018 |
| `yolox_tiny` | Application accepted | 34 | 38 | 28 | 10 | 6 | 0.7368 | 0.8235 | 0.9081 |
| `yolox_tiny` | Model ≥0.25 (diagnostic) | 34 | 40 | 28 | 12 | 6 | 0.7000 | 0.8235 | 0.9081 |
| `yolov8n` | Application accepted | 34 | 38 | 29 | 9 | 5 | 0.7632 | 0.8529 | 0.8879 |
| `yolov8n` | Model ≥0.25 (diagnostic) | 34 | 40 | 29 | 11 | 5 | 0.7250 | 0.8529 | 0.8879 |
| `detr_resnet50_quantized` | Application accepted | 34 | 78 | 31 | 47 | 3 | 0.3974 | 0.9118 | 0.9237 |
| `detr_resnet50_quantized` | Model ≥0.25 (diagnostic) | 34 | 113 | 31 | 82 | 3 | 0.2743 | 0.9118 | 0.9237 |

"Detections scored" is the number of application-accepted detections on the 13
scored fixtures (including false positives on scored negative fixtures); the
2 qualitative-only legacy fixtures are excluded from these metrics. Total
accepted across all 15 fixtures is in §7. `model_gt_threshold` is an additional
diagnostic view of NMS survivors with confidence ≥0.25 and a supported class
before min-size/cap filtering; it is not the application result.

### Per-class results (application accepted)

Entries are `TP/FP/FN` over fixtures where that class has ground truth or
predictions; classes with no ground truth and only false positives are listed
separately.

| Class | GT | `yolox_nano` | `yolox_tiny` | `yolov8n` | `detr_resnet50_quantized` |
| --- | ---: | --- | --- | --- | --- |
| `person` | 17 | 13/2/4 | 13/4/4 | 14/2/3 | 15/8/2 |
| `car` | 3 | 2/0/1 | 2/0/1 | 2/0/1 | 2/3/1 |
| `chair` | 4 | 4/1/0 | 4/1/0 | 4/1/0 | 4/2/0 |
| `couch` | 1 | 1/0/0 | 1/0/0 | 1/0/0 | 1/2/0 |
| `dining table` | 1 | 1/0/0 | 1/0/0 | 1/0/0 | 1/0/0 |
| `dog` | 1 | 1/0/0 | 1/0/0 | 1/0/0 | 1/0/0 |
| `bicycle` | 1 | 1/0/0 | 1/0/0 | 1/0/0 | 1/0/0 |
| `potted plant` | 6 | 5/0/1 | 5/0/1 | 5/2/1 | 6/17/0 |
| False-positive-only classes | 0 | `tie` 1, `vase` 2 | `tie` 3, `elephant` 2 | `tie` 1, `vase` 2, `book` 1 | `tie` 1, `vase` 5, `book` 2, `bench` 1, `backpack` 1, `clock` 1, `frisbee` 1, `truck` 1, `traffic light` 2 |

Person recall by slice (application accepted; matched/expected):

| Slice | `yolox_nano` | `yolox_tiny` | `yolov8n` | `detr_resnet50_quantized` |
| --- | --- | --- | --- | --- |
| All persons | 13/17 (0.7647) | 13/17 (0.7647) | 14/17 (0.8235) | 15/17 (0.8824) |
| Multi-person group | 3/3 | 3/3 | 3/3 | 3/3 |
| OTS clipped persons | 2/2 | 2/2 | 2/2 | 2/2 |
| Occluded persons | 2/2 | 2/2 | 2/2 | 2/2 |
| Character-sheet panels | 4/4 | 4/4 | 4/4 | 4/4 |
| Small distant persons | 0/3 | 0/3 | 0/3 | 1/3 |
| Small distant objects | 0/4 | 0/4 | 0/4 | 1/4 |
| Wide-shot foreground person | 0/1 | 0/1 | 1/1 | 1/1 |
| Photoreal CGI objects | 2/2 | 2/2 | 2/2 | 2/2 |
| Indoor furniture | 6/6 | 6/6 | 6/6 | 6/6 |
| Indoor potted plants | 4/5 | 4/5 | 4/5 | 5/5 |
| Outdoor objects | 3/3 | 3/3 | 3/3 | 3/3 |
| Legacy portrait person | 1/1 | 1/1 | 1/1 | 1/1 |

### Per-fixture results (application accepted, `TP/FP/FN`)

| Fixture | `yolox_nano` | `yolox_tiny` | `yolov8n` | `detr_resnet50_quantized` |
| --- | --- | --- | --- | --- |
| `prod_multi_person_group` | 3/1/0 | 3/1/0 | 3/1/0 | 3/0/0 |
| `prod_ots_composition` | 3/1/0 | 3/1/0 | 3/1/0 | 3/3/0 |
| `prod_occluded_person` | 2/1/0 | 2/1/0 | 2/0/0 | 2/4/0 |
| `prod_wide_shot_distant_people` | 0/0/5 | 0/1/5 | 1/1/4 | 2/4/3 |
| `prod_character_sheet_panel` | 4/0/0 | 4/2/0 | 4/0/0 | 4/1/0 |
| `prod_photoreal_cgi_still` | 2/0/0 | 2/0/0 | 2/1/0 | 2/4/0 |
| `prod_indoor_environment` | 10/2/1 | 10/0/1 | 10/3/1 | 11/10/0 |
| `prod_outdoor_environment` | 3/0/0 | 3/0/0 | 3/0/0 | 3/11/0 |
| `legacy_portrait_person` | 1/0/0 | 1/0/0 | 1/0/0 | 1/0/0 |
| `legacy_document_text_page` | 0/0/0 | 0/0/0 | 0/1/0 | 0/0/0 |
| `legacy_illustration_painting` | 0/1/0 | 0/4/0 | 0/1/0 | 0/9/0 |
| `legacy_taj_mahal` | 0/0/0 | 0/0/0 | 0/0/0 | 0/1/0 |
| `legacy_matterhorn` | 0/0/0 | 0/0/0 | 0/0/0 | 0/0/0 |

False positives on scored negative fixtures (accepted counts):
`yolox_nano` 1 (`legacy_illustration_painting`: `person`);
`yolox_tiny` 4 (`legacy_illustration_painting`: 2 `elephant`, 2 `person`);
`yolov8n` 2 (`legacy_document_text_page`: `book`; `legacy_illustration_painting`: `person`);
`detr_resnet50_quantized` 10 (`legacy_illustration_painting`: 9 across `car`, `person`, `truck`; `legacy_taj_mahal`: `potted plant` 1).
Qualitative-only accepted counts (not scored): `yolox_nano` living room 4,
chateau 1; `yolox_tiny` living room 2, chateau 0; `yolov8n` living room 5,
chateau 0; `detr_resnet50_quantized` living room 17, chateau 7.

Key observations:

- All candidates detected the 3 multi-person studio people, both clipped OTS
  people, both partially occluded people, all 4 character-sheet panels, the
  CGI person/car, all indoor furniture instances, and all outdoor objects.
- None of the evaluated models reliably detected the tiny distant people:
  YOLOX-Nano, YOLOX-Tiny and YOLOv8n matched 0/3 small distant persons (and
  0/4 small distant objects); DETR matched 1/3 small distant persons and 1/4
  small distant objects. This is a clear limitation for wide shots.
- YOLOX-Nano had the fewest false positives and best precision among the
  candidates, with the same recall as YOLOX-Tiny and only one fewer TP than
  YOLOv8n.
- DETR has the highest recall (31/34) and best mAP50 on this tiny set, but
  produces 47 false positives (precision 0.3974) and 45 false positives in the
  raw model ≥0.25 diagnostic view across scored fixtures, with 9 on the
  painting negative alone.

## 10. Coordinate validation (hard acceptance gate)

Coordinate correctness was treated as a hard requirement. All four candidates
passed `overall_geometry_status: pass` for all geometry checks below.

### Checks summary

| Check | Result for each candidate |
| --- | --- |
| Source → model-input → source round-trip | Pass. 8 image sizes: 1536x1024 landscape, 1024x1536 portrait, 1792x1024 wide, 425x640 portrait, 257x513 odd non-square, 640x640 square, 1333x777 odd landscape, 999x601 small odd landscape; 4 boxes per size including boundary/tiny boxes. Max absolute round-trip error 0.0 px (threshold ≤0.05 px). |
| Tensor marker alignment | Pass for all 8 sizes. Red marker at normalized ≈(0.30, 0.68), ~20% of min dimension, mapped into model input tensor and sampled channel matches expected channel order/scale: BGR for YOLOX (dominant channel sample `[0,0,255]`, margin 255 ≥ 20), RGB for YOLOv8n/DETR (thresholds 0.2 / 0.5 after normalization). |
| EXIF orientation | Pass for tags 3 (180°), 6 (90° CCW stored), 8 (90° CW stored), derived from `prod_multi_person_group.jpg` with pixels rotated and EXIF APP1 tag injected. All candidates decoded dimensions `[1536,1024]` equal to expected; content mean-abs-diff vs original 0.0657 / 0.262 / 0.2614; each candidate matched expected person IDs `p1`, `p2`, `p3`. |
| Downscaled image | Pass. 2× upscaled PNG `3072x2048` run through production `preprocess.prepare(max_dimension=2048)`: original dims `[3072,2048]`, analysis dims `[2048,1365]`, scale 0.666667; boxes mapped back via `to_source_bbox(..., scale)` + clamp; all candidates matched `p1`, `p2`, `p3`; out-of-bounds accepted 0. Reconstructed y may differ by ≤1 source px because resized height 1365 is a truncated division of 2048×2048/3072; clamped. |
| Boundary detections | Pass. `prod_ots_composition` accepted boxes touching boundary: Nano 0, Tiny 2, YOLOv8n 1, DETR 2; `prod_outdoor_environment`: Nano 0, Tiny 0, YOLOv8n 0, DETR 3. Matched clipped expected IDs: OTS `p_fg`, `p_facing`; outdoor `car_red`. Out-of-bounds accepted after clamping: 0 for every candidate. |
| Browser overlay alignment | Passed for compliant content-box overlay; naive overlay over `object-fit: contain`/`cover` measured as misaligned (see below). Validated in a real browser outside the container against the original displayed image. |

### Browser overlay alignment measurement

No detection overlay UI exists in M3.1 (visualization is M3.5 scope). A
standalone browser test was run with the in-app browser at viewport 526x616,
device pixel ratio 1.25, displaying the original `prod_multi_person_group.jpg`
(1536x1024) and the expected normalized `p1` box
(`[0.095, 0.05, 0.28, 0.91]`) via temporary local HTML/temp pages (not
committed). Rectangles were measured from the live DOM (`getBoundingClientRect`)
and compared with the SVG overlay rectangle.

| Display configuration | Image element box (left, top, w, h) | Rendered image content box (left, top, w, h) | Expected `p1` overlay (left, top, w, h) | Naive SVG overlay (left, top, w, h) | Error naive − expected (left, top, w, h) px |
| --- | --- | --- | --- | --- | --- |
| Compliant tight wrapper: `img {display:block; width:100%; height:auto}`, wrapper `position:relative`, SVG `position:absolute; inset:0; width:100%; height:100%`, `viewBox="0 0 1 1"`, `preserveAspectRatio="none"` | 20, 74, 471.2, 314.125 | 20, 74, 471.2, 314.125 | 64.764, 89.706, 87.172, 270.15 | 64.764, 89.706, 87.172, 270.15 | 0, 0, 0, 0 — `overlayMatchesContentBox: true` |
| Naive overlay over `object-fit: contain` container 600x300 | 20, 426.125, 600, 300 | 95, 426.125, 450, 300 | 137.75, 441.125, 83.25, 258 | 77, 441.125, 111, 258 | **-60.75**, 0, **+27.75**, 0 |
| Naive overlay over `object-fit: cover` container 400x500 | 20, 764.125, 400, 500 | -155, 764.125, 750, 500 (cropped by container) | -83.75, 789.125, 138.75, 430 | 58, 789.125, 74, 430 | **+141.75**, 0, **-64.75**, 0 (expected box extends outside container due to crop) |

Contract conclusion:

- Normalized coordinates `[0..1]` align with the displayed original image
  **only when the overlay box exactly equals the rendered image content box**.
  The tight-wrapper configuration above satisfies this and produced 0 px
  error for all measured edges.
- Putting a normalized-coordinate SVG over the outer container box is wrong
  whenever CSS fitting crops or letterboxes the image. `object-fit: contain`
  introduces letterbox offsets and scale differences; `object-fit: cover` crops
  the image and maps normalized coordinates outside the visible container.
  Those configurations require computing the rendered content box (offset and
  display scale) or mapping/cropping normalized coordinates explicitly before
  placing overlay elements.
- M3.5 implementation must adopt the content-box overlay contract (or explicit
  transform/crop mapping) and add an automated browser regression test covering
  at least top-left/bottom-right boxes, `contain`, `cover`, portrait and
  landscape images, and non-square containers.

## 11. Class coverage and unsupported classes

- Evaluated candidates natively support the 80 COCO classes (`person`,
  `bicycle`, `car`, `motorcycle`, `airplane`, `bus`, `train`, `truck`, `boat`,
  `traffic light`, `fire hydrant`, `stop sign`, `parking meter`, `bench`,
  `bird`, `cat`, `dog`, `horse`, `sheep`, `cow`, `elephant`, `bear`, `zebra`,
  `giraffe`, `backpack`, `umbrella`, `handbag`, `tie`, `suitcase`, `frisbee`,
  `skis`, `snowboard`, `sports ball`, `kite`, `baseball bat`, `baseball
  glove`, `skateboard`, `surfboard`, `tennis racket`, `bottle`, `wine glass`,
  `cup`, `fork`, `knife`, `spoon`, `bowl`, `banana`, `apple`, `sandwich`,
  `orange`, `broccoli`, `carrot`, `hot dog`, `pizza`, `donut`, `cake`,
  `chair`, `couch`, `potted plant`, `bed`, `dining table`, `toilet`, `tv`,
  `laptop`, `mouse`, `remote`, `keyboard`, `cell phone`, `microwave`, `oven`,
  `toaster`, `sink`, `refrigerator`, `book`, `clock`, `vase`, `scissors`,
  `teddy bear`, `hair drier`, `toothbrush`).
- **Unsupported by all evaluated candidates: `door`, `window`, `building`.**
  They are recorded as unsupported and are never mapped from an unrelated
  class. The outdoor street fixture contains brick buildings and the Taj Mahal
  fixture contains a building, but neither yields supported-class ground truth
  for `building`; any model prediction of another COCO class there counts as a
  false positive.
- DETR uses a 91-label config space with gap labels including `window` and
  `door` (plus `N/A`, `street sign`, `hat`, `shoe`, `eye glasses`, `plate`,
  `mirror`, `desk`, `blender`). Only the 80 COCO names are accepted; gap labels
  are application-filtered as `unsupported_class` if they reach the filter.
  `building` is absent from DETR's label space as well.
- No open-vocabulary/OWL-family candidate was downloaded or evaluated in
  M3.1, so door/window/building coverage remains an explicit scope gap. In
  M3.2 the engine must expose `class_coverage` with these classes marked
  `unsupported` unless a separately approved model evaluation resolves them.

## 12. Conservative semantics and limitations

Conservative detection semantics (apply to M3 and later):

- Detection establishes only that a model detected an object of a generic
  class within a region of the image. It does not establish complete character
  visibility, full-body visibility, absence of occlusion, definitive unique
  character count, or character identity.
- The character-sheet panel fixture contains four figures of the same
  fictional character. Four detected `person` regions are four panel figures,
  not four unique people and not identity recognition.
- Clipped/occluded people are matched against their visible extent; a match
  must not be reported as showing the whole person or absence of occlusion.
- No face recognition, person re-identification, embeddings, tracking or
  identity attributes are implemented or planned in M3.

Evaluation limitations:

- Small internally generated/legacy fixture set (13 scored, 2 qualitative) with
  a single annotator; boxes are approximate, especially tiny distant figures.
- Synthetic ImageGen images differ from real production footage in lighting,
  compression, motion blur, lens distortion and occlusion patterns. These
  numbers are for candidate comparison only; no general accuracy,
  calibration or robustness claim is made.
- Omitted tiny/ambiguous background instances count as false positives, so
  precision numbers are pessimistic in some scenes.
- `prod_wide_shot_distant_people` shows the main weakness: all 416/640-scale
  models missed most tiny distant people; DETR found only one of three.
- CPU timing is host-dependent (WSL2 AMD Ryzen 7 7840HS, single intra/inter-op
  thread); production hardware/thread settings may differ. Image decode is
  outside the timed detector stage.
- M3.1 evaluation scripts were copied into the running container for
  execution; they are not yet part of the production API/engine path and were
  not added to the runtime requirements or health registry.
- Browser overlay alignment was validated on a standalone page; no product
  overlay UI exists yet. EXIF-rotated browser display behavior must be covered
  by the M3.5 automated overlay regression.
- Model weights live in gitignored `.data/models/candidates/detection/`;
  provisioning is explicit and offline inference never downloads weights.

## 13. Recommendation

**Recommended primary detector for M3 integration (pending approval):
`yolox_nano` (`yolox_nano.onnx`, YOLOX-Nano 416, Apache-2.0).**

Rationale:

1. **License:** Apache-2.0 release/repository path is permissive for
   commercial deployment (with attribution and confirmation of release-asset
   coverage); avoids YOLOv8n's AGPL-3.0 network-copyleft risk and DETR
   conversion-repo license ambiguity.
2. **CPU performance:** fastest median latency (16.44 ms), smallest memory
   footprint (151.52 MB peak RSS) and fastest cold init/warmup among all
   candidates.
3. **Accuracy on this fixture set:** highest application precision (0.8235),
   tied recall with YOLOX-Tiny (0.8235) and mAP50 0.9018; best balance of
   precision/recall. YOLOX-Tiny is 3.7× slower for no recall gain and lower
   precision; YOLOv8n is 5.7× slower with slightly higher recall (0.8529) but
   lower precision and AGPL-3.0 risk; DETR finds slightly more true positives
   but produces 47 false positives, takes ~1.08 s median, and peaks at 1.12 GB
   RSS.
4. **Class coverage:** all COCO-80 candidates lack `door`, `window`, `building`.
   Recommend explicitly launching M3 with those classes marked unsupported
   unless product requires a separate open-vocabulary/custom detector
   feasibility spike. If higher capacity is later needed, YOLOX-Tiny can be
   evaluated as a same-family Apache-2.0 alternative.

Known limitations to accept with this recommendation: tiny/distant people in
wide shots are largely missed (0/3 for YOLOX-Nano), indoor potted plant
recall is 4/5, a few non-target COCO classes (`tie`, `vase`) appear as false
positives, and the fixture set is too small to estimate general accuracy.

**Next step:** await approval before implementing the detection engine
(M3.2+). No engine, health, registry, API or frontend changes have been made
in M3.1.
