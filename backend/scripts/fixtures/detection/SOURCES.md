# Detection fixture sources and annotation methodology

This directory contains the M3.1 detection evaluation fixtures used by
`scripts/benchmark_detection.py` and documented in
`docs/evaluations/object-detection-evaluation.md`.

The set is deliberately small and internally annotated. It is intended for
candidate comparison, coordinate validation and regression smoke testing only.
It must **not** be used to claim general real-world detection accuracy.

## Production-style generated fixtures (8)

All eight `prod_*.jpg` images were generated specifically for this evaluation
with the Qoder ImageGen tool on 2026-12-20 from text prompts, then converted
from the generated PNG to JPEG (quality 92) with no cropping or resizing. They
contain no third-party source imagery. The original generated PNGs remain in
the repository under `docs/sample-images/`:

| File | Dimensions | Original generated PNG | Prompt summary |
| --- | --- | --- | --- |
| `prod_multi_person_group.jpg` | 1536x1024 | `docs/sample-images/prod_multi_person_group_1797770739343_e3dff196.png` | Studio full-body group photo of three adults in blue, green and red jackets against a gray wall and floor |
| `prod_ots_composition.jpg` | 1536x1024 | `docs/sample-images/prod_ots_composition_1797770773041_8f621d87.png` | Warm interior over-the-shoulder composition with a foreground person cropped by the frame and a facing woman |
| `prod_occluded_person.jpg` | 1536x1024 | `docs/sample-images/prod_occluded_person_1797770794211_8dddcd41.png` | Warehouse crates/shelving with a man on the left behind a foreground crate and a woman on the right behind a counter/shelf |
| `prod_wide_shot_distant_people.jpg` | 1792x1024 | `docs/sample-images/prod_wide_shot_distant_people_1797770823809_826ea3fd.png` | Wide desert-road sunset scene with two tiny distant people, a tiny car, a small walking person and a foreground figure |
| `prod_character_sheet_panel.jpg` | 1536x1024 | `docs/sample-images/prod_character_sheet_panel_1797770872855_d17c975b.png` | Four side-by-side full-body turnaround panels of one fictional adult in a teal jacket on an off-white background, no text |
| `prod_photoreal_cgi_still.jpg` | 1536x1024 | `docs/sample-images/prod_photoreal_cgi_still_1797770898192_a185e930.png` | Photorealistic CGI look: person in a yellow raincoat and a blue compact car on a rainy city street |
| `prod_indoor_environment.jpg` | 1536x1024 | `docs/sample-images/prod_indoor_environment_1797770927721_93f041ac.png` | Living-room set with no people: gray sofa, two wooden armchairs, wooden dining table and foreground chairs, plants, shelving and window |
| `prod_outdoor_environment.jpg` | 1536x1024 | `docs/sample-images/prod_outdoor_environment_1797770964476_26f2628f.png` | Cobblestone street with no people: red compact car near the left edge, brown dog in the center, black bicycle on the right, brick buildings |

License/provenance: internally generated evaluation fixtures for this
repository; no third-party source imagery; intended only for local/offline
evaluation and regression checks.

## Legacy M2 fixtures reused (7)

These files live in `../classification/` and retain their original sources
and licenses recorded in `../classification/SOURCES.md`:

| File | Origin / author | License | Source |
| --- | --- | --- | --- |
| `photo_person_portrait.jpg` | Dmitry Makeev (M2 fixture) | CC BY-SA 4.0 | https://upload.wikimedia.org/wikipedia/commons/9/92/Russia._portrait_of_a_woman_with_dark_hair.jpg |
| `document_text_page.png` | Deterministic OpenCV render (repository fixture) | Repository fixture | Generated locally; no third-party source |
| `illustration_landscape_painting.jpg` | Lars Hertervig, Stavanger kunstmuseum (M2 fixture) | Public domain | https://upload.wikimedia.org/wikipedia/commons/d/d2/Lars_Hertervig_-_Landskap_-_Stavanger_kunstmuseum_-_SG.0296.jpg |
| `photo_architecture_taj_mahal.jpg` | Yann; edited by King of Hearts (M2 fixture) | CC BY-SA 3.0 | https://upload.wikimedia.org/wikipedia/commons/7/74/Taj_Mahal%2C_Agra%2C_India_edit2.jpg |
| `photo_landscape_matterhorn.jpg` | Haw777 (M2 fixture) | CC0 | https://commons.wikimedia.org/wiki/File:Matterhorn_2026-07-13.jpg |
| `photo_indoor_living_room.jpg` | Vyacheslav Argenberg (M2 fixture) | CC BY 4.0 | https://upload.wikimedia.org/wikipedia/commons/0/02/IKEA_store%2C_Interior_design%2C_Living_room%2C_Rostov-on-Don%2C_Russia.jpg |
| `photo_night_chateau_frontenac.jpg` | Wikimedia Commons contributor (M2 fixture) | CC0 | https://commons.wikimedia.org/wiki/File:Chateau_Frontenac_illuminated_at_night_in_Quebec_City.jpg |

Attribution for CC BY / CC BY-SA images is retained here as required by the
licenses. These images are used only as offline evaluation/regression fixtures.
`photo_indoor_living_room.jpg` and `photo_night_chateau_frontenac.jpg` are
included qualitatively only (not exhaustively annotated and not scored).

## Coordinate-validation fixtures

Coordinate validation in `scripts/benchmark_detection.py` derives its test
inputs deterministically at runtime from the committed fixtures above:

- A synthetic geometric image with a known marker rectangle in multiple
  landscape, portrait, square and odd-dimension sizes to verify
  source -> model-input -> source round-trip mapping for each candidate.
- An EXIF orientation JPEG derived from `prod_multi_person_group.jpg` (stored
  pixels rotated and an EXIF APP1 Orientation tag injected) to verify that the
  decode path performs EXIF orientation correction and that mapped boxes align
  with the orientation-corrected original coordinates.
- A 2x upscaled copy (3072x2048) of `prod_multi_person_group.jpg` to exercise
  the production `preprocess.prepare(max_dimension=2048)` downscale path and
  map boxes back to original source pixels.
- Browser overlay alignment checks use the same fixture and expected boxes to
  compare normalized-coordinate overlays against the displayed image box.
  Overlay alignment is only valid when the overlay covers the rendered image
  content box; CSS `object-fit: contain` letterboxing and `object-fit: cover`
  cropping break naive full-container overlays and are measured explicitly.

## Annotation methodology

- Single evaluator; not independent double annotation.
- Annotations were estimated manually from 5% and 10% coordinate-grid overlays
  rendered on 2026-12-20. Every expected box is stored normalized in manifest
  `bbox_norm` with order `[x_min, y_min, x_max, y_max]`.
- Boxes describe the **visible extent** of each annotated instance in the
  decoded, orientation-corrected image. Clipped and occluded cases are boxed to
  the visible region, not to an inferred full body.
- Tiny distant figures (sub-50 px) are approximate to roughly +/-0.005
  normalized per edge.
- Prominent instances of supported COCO classes are annotated for scored
  production fixtures. Very small/ambiguous background instances may be
  omitted, and predictions on such omitted instances count as false positives.
- `prod_character_sheet_panel.jpg` contains four visible person figures of the
  same fictional character in separate panels. It is not a definitive
  unique-character count and implies no identity, face recognition or
  character-name capability.
- `legacy_portrait_person` is a close-up where visible clothing reaches frame
  edges; its person box spans the visible person extent and is flagged clipped.
- Door, window and building are not supported by the evaluated COCO-80
  candidate taxonomies. They are recorded as unsupported, never mapped from
  unrelated classes.

## Limitations

- Small synthetic/legacy fixture set with single-annotator approximate boxes.
- Distribution differs from real production footage; no claim of general
  detection accuracy, calibration or robustness is made.
- Some expected boxes, especially tiny distant figures, are uncertain relative
  to the evaluation IoU threshold; results are indicative only.
