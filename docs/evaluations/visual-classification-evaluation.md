# Visual-content classification evaluation (M2)

M2 separates two independent layers:

1. **Asset-role classification** (`services/cv/asset_role.py`) maps explicit
   upload metadata to an application role: `character_reference`,
   `environment_reference`, `mastershot`, `production_shot`, `document`,
   `other` or `unknown`. It never reads pixels (`uses_image_pixels: false`).
2. **Visual-content classification** (`services/cv/classifier.py`) reads only
   image pixels and reports observable characteristics (`indoor_scene` /
   `outdoor_scene`, `architecture`, `landscape`, `photograph` / `illustration`,
   `daytime` / `nighttime`, `person_present` / `person_absent`,
   `document` / `not_document`). It never outputs application roles or
   character identities.

## Candidate models compared

All candidates were run on the same 7 repository fixtures (see
`backend/scripts/fixtures/classification/` and `SOURCES.md`) on the same CPU
container using `backend/scripts/benchmark_classification.py` with
`CV_CLASSIFICATION_MIN_CONFIDENCE=0.65`. "Matched" counts the 23 expected
group/label pairs in `manifest.json`; "Forbidden" counts confident wrong labels
drawn from each fixture's forbidden list.

| Candidate | License | Artifact size | Cold load | Median inference | Required groups directly predicted | Matched | Forbidden |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A. CLIP ViT-B/32 int8 ONNX (zero-shot) | MIT | 155.8 MB | 2427 ms | 27.1 ms | 7/7 | 23/23 | 0 |
| B. MobileNetV2-050 ImageNet-1k ONNX | Apache-2.0 | 7.9 MB | 75 ms | 2.7 ms | 0/7 (object classes only) | 6/23* | 0 |
| C. OpenCV deterministic heuristics | Apache-2.0 | 0 MB | 0 ms | 1.8 ms | 0/7 (2 groups as uncertain hints) | 0/23 | 0 |

\* MobileNetV2 matched via a permissive hand-written keyword map from ImageNet
class names to M2 attributes; it has no direct probability for any M2 group.

### Candidate B observations (MobileNetV2-050, timm preprocessing)

Top-5 predictions per fixture:

| Fixture | Top-5 ImageNet classes | Mapped attributes |
| --- | --- | --- |
| `photo_indoor_living_room.jpg` | shoe shop 0.144, forklift 0.042, dumbbell 0.038, barbell 0.033, library 0.032 | indoor_scene |
| `photo_architecture_taj_mahal.jpg` | mosque 0.628, dome 0.193, church 0.032, palace 0.026, monastery 0.016 | architecture |
| `photo_landscape_matterhorn.jpg` | castle 0.136, valley 0.075, alp 0.074, promontory 0.068, thatch 0.033 | architecture, landscape |
| `photo_night_chateau_frontenac.jpg` | palace 0.355, castle 0.192, fountain 0.118, monastery 0.038, lakeside 0.026 | architecture, landscape |
| `photo_person_portrait.jpg` | stole 0.374, wig 0.187, kimono 0.052, hair slide 0.022, poncho 0.016 | (none) |
| `illustration_landscape_painting.jpg` | cliff 0.134, valley 0.117, geyser 0.069, Arabian camel 0.061, alp 0.058 | landscape |
| `document_text_page.png` | web site 0.677, menu 0.082, crossword puzzle 0.006, envelope 0.004, slide rule 0.003 | document |

MobileNetV2 is fast and small but fixed to 1,000 ImageNet object classes. It
cannot express indoor/outdoor scene, photograph vs illustration, day vs night,
generic person presence (the portrait fixture returns clothing and hair
accessories, not `person`), or "no architecture"/"no landscape" negatives.
The Matterhorn photo is misread as `castle`. It therefore cannot satisfy the
M2 attributes without a new task-specific classifier head and labelled data.

### Candidate C observations (OpenCV deterministic fallback)

The deterministic path measures luminance, saturation, colorfulness and edge
density. It always marks its style/time hints uncertain because a dark interior
is not distinguishable from a night exterior by mean luminance alone, and it
leaves scene, architecture, landscape, document and people groups `unknown`.
It remains the fallback when the model is unavailable so analysis never fails.

## Selected candidate: CLIP ViT-B/32 int8 ONNX (zero-shot)

- Artifacts: `Xenova/clip-vit-base-patch32` quantized split towers
  (`vision_model_quantized.onnx` 89.1 MB, `text_model_quantized.onnx`
  64.5 MB, `tokenizer.json` 2.2 MB), source base model
  `openai/clip-vit-base-patch32` (MIT).
- Runtime: `onnxruntime` CPUExecutionProvider + `tokenizers`, installed from
  optional `backend/requirements-classifier.txt`; downloaded once with
  `backend/scripts/download_classifier_model.py` (SHA-256 pinned). No network
  call happens during inference.
- Preprocessing: shortest-edge resize to 224 (bicubic), center crop 224,
  CLIP mean/std normalization, `pixel_values [1,3,224,224]`.
- Prompts (`CV_CLASSIFICATION_PROMPT_VERSION=v1`): per-group candidate phrases
  averaged over three templates (`"{}"`, `"a photo of {}"`, `"a picture of {}"`),
  L2-normalized, compared to the L2-normalized image embedding with logit
  scale 100 and softmax per group. Groups are scored independently so an image
  can be `outdoor_scene` + `architecture` + `photograph` + `daytime` at once.
- Uncertainty: each group's top label is confident only when its softmax
  confidence is `>= CV_CLASSIFICATION_MIN_CONFIDENCE` (default 0.65);
  otherwise it stays in `uncertain_labels` and is never presented as a fact.
- Person count: never inferred from CLIP. `count` comes only from the YOLO
  detector when `detections.status == "ok"` and a `person` count exists;
  otherwise `count` is null. CLIP's `people` group contributes presence only,
  and a YOLO count resolves an `unknown`/`uncertain` presence with
  `presence_source: "yolo_count"`.

### Measured CLIP predictions (fixtures, threshold 0.65)

| Fixture | Confident labels (confidence) | Uncertain groups (top label) |
| --- | --- | --- |
| `photo_indoor_living_room.jpg` | indoor_scene 0.986, no_architecture 0.705, no_landscape 0.968, photograph 0.803, person_absent 0.762, not_document 0.753 | time_of_day (nighttime 0.537) |
| `photo_architecture_taj_mahal.jpg` | architecture 0.967, no_landscape 0.767, photograph 0.858, daytime 0.664, person_absent 0.741, not_document 0.883 | setting (outdoor_scene 0.583) |
| `photo_landscape_matterhorn.jpg` | outdoor_scene 0.900, landscape 0.991, photograph 0.958, daytime 0.657, person_absent 0.747, not_document 0.875 | architecture (no_architecture 0.611) |
| `photo_night_chateau_frontenac.jpg` | outdoor_scene 0.766, architecture 0.917, photograph 0.902, nighttime 0.903, person_absent 0.696, not_document 0.958 | landscape (no_landscape 0.510) |
| `photo_person_portrait.jpg` | no_architecture 0.761, no_landscape 0.978, photograph 0.664, person_present 0.941, not_document 0.809 | setting (indoor_scene 0.511), time_of_day (daytime 0.627) |
| `illustration_landscape_painting.jpg` | outdoor_scene 0.732, landscape 0.960, illustration 0.893, person_absent 0.783, not_document 0.828 | architecture (architecture 0.593), time_of_day (daytime 0.536) |
| `document_text_page.png` | no_architecture 0.760, no_landscape 0.982, photograph 0.861, document 0.964 | setting (indoor_scene 0.508), time_of_day (daytime 0.624), people (person_present 0.571) |

### Known limitations

- Zero-shot CLIP confidences near the threshold can flip: Taj Mahal daytime
  (0.664) and Matterhorn daytime (0.657) are close to 0.65. Their top labels
  are correct but should be read as moderate-confidence.
- Day/night is only reported when sufficiently supported; the living-room and
  portrait interiors stay uncertain rather than asserting night.
- A document page is classified `photograph` by style (it is a rendered/raster
  image, not a painting); the `document` group carries the page fact.
- The model describes observable visual characteristics only. It does not
  identify fictional characters, infer story roles or judge prompt compliance.
- Without optional runtime packages/model files the module reports
  `unavailable` in `/api/health`, content classification degrades to
  `partial` OpenCV measurements with zero confident labels, and the rest of
  the analysis pipeline continues unchanged.

## Evidence schema (two separate sections)

```jsonc
{
  "asset_role": {
    "status": "ok",                 // or "unknown"
    "role": "production_shot",      // character_reference | environment_reference | mastershot | production_shot | document | other | unknown
    "confidence": 1.0,
    "source": "upload_metadata",    // upload_metadata | project_metadata | none
    "visual_inference": false,
    "provenance": { "component": "asset_role", "method": "context_mapping", "uses_image_pixels": false }
  },
  "classification": {
    "status": "ok",                 // ok | partial | disabled | skipped | failed | unavailable
    "method": "zero_shot_clip",     // or opencv_heuristics
    "model": { "id": "clip-vit-base-patch32-int8", "framework": "onnxruntime", "framework_version": "1.20.1", "license": "MIT", "prompt_version": "v1" },
    "thresholds": { "min_confidence": 0.65, "logit_scale": 100.0, "prompt_version": "v1" },
    "groups": { "setting": { "label": "outdoor_scene", "confidence": 0.9, "uncertain": false, "scores": [] } },
    "labels": [],
    "confident_labels": ["outdoor_scene", "landscape"],
    "uncertain_labels": ["architecture"],
    "person": { "presence": "absent", "confidence": 0.747, "presence_source": "model", "count": null, "count_status": "unavailable", "count_source": null }
  }
}
```

The same fixture uploaded as a query `generated` frame and as a `character`
reference yields `asset_role.role = production_shot` vs `character_reference`
while `classification` is byte-for-byte identical (verified by
`scripts/check_classification.py`).

## Reproducing

```bash
# inside the backend container/environment
pip install -r requirements-classifier.txt
python scripts/download_classifier_model.py
python scripts/check_classification.py --base-url http://127.0.0.1:8000
python scripts/benchmark_classification.py
```

Candidate B artifacts are optional for the benchmark; they are not required
by the application.
