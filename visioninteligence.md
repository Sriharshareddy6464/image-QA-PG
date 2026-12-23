# Visual Intelligence Foundation
## IMG QA | Technical Development Specification

**Document:** `visualintelligence.md`  
**Project:** IMG QA  
**Target:** Visual Intelligence Foundation  
**Current application baseline:** v0.7  
**Current Git HEAD:** `c34e804`  
**Status:** Proposed development roadmap

---

# 1. Objective

Transform IMG QA from a basic image-quality and evidence extraction application into a structured visual intelligence system capable of understanding, analyzing, identifying, separating, measuring and comparing visual elements.

The system should eventually understand:

- What objects and characters are present in an image.
- Where each object is located.
- Which pixels belong to each object.
- How objects overlap or interact spatially.
- Which visual characteristics distinguish one object from another.
- Whether the same character or object appears across multiple images.
- How visual elements differ between a reference image and a production image.
- How extracted visual evidence can support production-shot quality assurance.

The objective is not simply to install computer vision libraries.

**The objective is to build a reliable, reusable visual evidence pipeline that can support Query, Project and Batch workflows.**

The system must extract measurable evidence, preserve its relationship to the original image, and expose that evidence through structured APIs.

---

# 2. Existing Application Baseline

The following is the verified baseline from the December 9, 2026 application checks.

## 2.1 Existing infrastructure

| Component | Current status |
|---|---|
| FastAPI backend | Operational |
| React frontend | Operational |
| PostgreSQL | Operational |
| pgvector extension | Installed |
| Redis | Operational |
| Redis job queue | Operational |
| Docker Compose | Operational |
| Query workflow | Integration checks passed |
| Batch workflow | Integration checks passed |
| Project workflow | Existing workflow, not retested in the latest baseline |

Git HEAD: `c34e804`

Working tree was clean during the reported verification.

## 2.2 Existing computer vision capabilities

| Module | Health status |
|---|---|
| OpenCV | Ready |
| YOLO | Unavailable |
| Segmentation | Disabled |
| OCR | Unavailable |
| MediaPipe | Unavailable |
| Depth estimation | Disabled |

The current CV test confirms basic OpenCV analysis, quality measurements, palette extraction, automatic analysis and manual reruns.

It does not establish that object detection, segmentation, tracking, visual embeddings or persistent geometric feature extraction are implemented.

## 2.3 Important implementation rule

Before modifying the application, inspect the actual implementation.

Do not assume that a module exists just because:

- A Python package is installed.
- A database extension is enabled.
- A health endpoint contains a module name.
- A frontend component displays a corresponding label.
- A previous coding-agent report claims that a capability works.

Verify actual execution and output.

---

# 3. Core Engineering Principles

Every milestone must follow these principles.

## 3.1 Local-first visual processing

The primary visual analysis pipeline should run locally within the existing application infrastructure.

Preferred processing components:

- OpenCV for image processing.
- YOLO-family models for object detection.
- Segmentation models for pixel-level object separation.
- OCR engines for text extraction.
- MediaPipe or equivalent models for supported landmarks and pose estimation.
- Depth estimation models for relative spatial depth.
- Embedding models for visual similarity.

External LLM APIs must not be mandatory for image evidence extraction.

Text models may optionally interpret already-extracted evidence, explain results or assist with natural-language queries.

## 3.2 Evidence before interpretation

The system must distinguish:

1. Raw source image.
2. Extracted visual evidence.
3. Model predictions.
4. Derived measurements.
5. Interpretation or QA conclusions.

For example:

A model detects a person with confidence 0.91.

That is a detection result, not proof that the person is the expected character.

Identity matching requires additional evidence and a separate decision process.

## 3.3 Preserve source traceability

Every extracted feature must retain:

- Original asset ID.
- Original file reference.
- Image dimensions.
- Processing timestamp.
- Processing pipeline version.
- Model name and version, when applicable.
- Coordinate system.
- Confidence, when applicable.
- Processing status.

Never lose the relationship between extracted evidence and its source image.

## 3.4 Preserve geometry

The system must not store only descriptions such as:

"Character located near the left side."

Where possible, preserve the underlying numerical information:

- Bounding boxes.
- Segmentation masks.
- Contours.
- Keypoints.
- Centroids.
- Relative positions.
- Spatial relationships.
- Normalized coordinates.

All geometry must be traceable to the original image dimensions.

## 3.5 Graceful degradation

Unavailable models must not crash the entire pipeline.

For example:

- OpenCV available, YOLO unavailable: continue with OpenCV.
- OCR unavailable: report OCR as unavailable.
- Segmentation fails: preserve detection results.
- Embedding model unavailable: skip similarity processing and report why.

Do not silently substitute a different result or claim a capability was completed when it was skipped.

## 3.6 Preserve existing workflows

Do not break:

- Query Studio.
- Project Studio.
- Batch Studio.
- Existing session management.
- Existing upload categories.
- Redis job processing.
- Deterministic prompt generation.
- Existing database records.

Visual Intelligence must become a shared capability rather than a separate application.

---

# 4. Proposed Architecture

The target architecture should follow this processing flow.

```text
                    ORIGINAL IMAGE
                          |
                          v
                  ASSET VALIDATION
                          |
                          v
                  IMAGE PREPROCESSING
                          |
                          v
                VISUAL INTELLIGENCE ENGINE
                          |
          +---------------+----------------+
          |               |                |
          v               v                v
     CLASSIFICATION   OBJECT DETECTION   OCR
          |               |                |
          +---------------+----------------+
                          |
                          v
                  INSTANCE SEGMENTATION
                          |
                          v
                GEOMETRIC FEATURE EXTRACTION
                          |
                 +--------+--------+
                 |                 |
                 v                 v
            LANDMARKS          DEPTH MAP
                 |                 |
                 +--------+--------+
                          |
                          v
                  VISUAL EMBEDDINGS
                          |
                          v
                 EVIDENCE AGGREGATION
                          |
                          v
                  PERSISTENT STORAGE
                          |
                          v
                VISUAL INTELLIGENCE API
                          |
             +------------+------------+
             |            |            |
             v            v            v
           QUERY        PROJECT       BATCH
             |            |            |
             +------------+------------+
                          |
                          v
                   QA AND PROMPT ENGINE
```

This is a target architecture, not a requirement to implement every component in one release.

The coding agent must first map the existing architecture and identify which parts already exist.

---

# 5. Milestone Roadmap

| Milestone | Scope | Priority |
|---|---|---|
| M0 | Existing implementation audit | Critical |
| M1 | CV foundation and model management | Critical |
| M2 | Image classification | High |
| M3 | Object detection | High |
| M4 | Instance segmentation | High |
| M5 | Geometric feature extraction | Critical |
| M6 | Object tracking and identity continuity | High |
| M7 | Visual embeddings and similarity | High |
| M8 | Persistent visual evidence and vector storage | Critical |
| M9 | Visual comparison and QA integration | Critical |
| M10 | Frontend visual intelligence interface | High |
| M11 | Reliability, performance and deployment validation | Critical |

Milestones must be implemented in order unless the initial audit establishes that a dependency already exists and is verified.

---

# M0. Existing Implementation Audit

**Objective:** Understand the existing codebase before writing or changing code.

This milestone is mandatory.

## Tasks

### M0.1. Inspect existing computer vision implementation

Locate and inspect:

- CV service and engine files.
- Image upload and processing pipeline.
- Image preprocessing utilities.
- Existing OpenCV operations.
- Model-loading code.
- Detection or classification code, if any.
- OCR integration.
- Segmentation integration.
- MediaPipe integration.
- Depth estimation integration.
- Analysis task execution.
- Manual rerun functionality.

Identify the actual entry points and dependencies.

### M0.2. Inspect backend integration

Inspect:

- FastAPI routes.
- Request and response schemas.
- Session and asset models.
- CV processing services.
- Redis queue integration.
- Job status transitions.
- Error handling.
- Background processing.
- Existing database relationships.

Determine how visual analysis currently moves from uploaded asset to stored evidence.

### M0.3. Inspect database and storage

Inspect:

- SQLAlchemy models.
- Alembic migrations.
- PostgreSQL configuration.
- Existing pgvector configuration.
- Asset storage strategy.
- Evidence storage.
- File cleanup behavior.

Determine whether masks, bounding boxes, coordinates, landmarks or embeddings are already stored.

### M0.4. Inspect frontend

Inspect:

- `AnalysisPanel.jsx`.
- Existing Query Studio CV panel.
- Asset upload components.
- Analysis result components.
- Loading and error states.
- Existing API integration.

Do not redesign the frontend during this audit.

### M0.5. Establish a baseline

Run existing tests and capture:

- Current test results.
- Current API responses.
- Existing health endpoint.
- Available model dependencies.
- Docker image dependencies.
- Current database schema.
- Current Git state.

### M0.6. Produce an audit report

Create:

`docs/visual-intelligence-audit.md`

The report must contain:

1. Existing architecture.
2. Existing CV modules.
3. Actual implemented capabilities.
4. Installed but unused dependencies.
5. Missing dependencies.
6. Existing database support.
7. Existing API support.
8. Existing frontend support.
9. Known bugs and technical limitations.
10. Recommended implementation changes.
11. Files likely to be modified.
12. Risks to existing workflows.

## Acceptance criteria

- Existing implementation is mapped.
- No assumptions are presented as verified functionality.
- Existing tests are recorded.
- No production code has been changed.
- Audit document is complete.

**Deliverable:** `docs/visual-intelligence-audit.md`

---

# M1. CV Foundation and Model Management

**Objective:** Establish a reliable foundation for running multiple computer vision models locally.

Do not implement all visual intelligence features in this milestone.

## Tasks

### M1.1. Create a unified CV engine

Establish a consistent service interface for visual processing.

The interface should support operations such as:

- Image validation.
- Preprocessing.
- Classification.
- Detection.
- Segmentation.
- OCR.
- Landmark extraction.
- Depth estimation.
- Embedding extraction.

Use separate service modules for individual capabilities.

Avoid one enormous CV service containing every model and operation.

### M1.2. Model registry

Create a model registry that records:

- Model identifier.
- Model name.
- Model version.
- Task type.
- Framework.
- Input requirements.
- Output format.
- Device support.
- Availability.
- Configuration.
- Model file location.

The registry should distinguish:

- Installed.
- Available.
- Loading.
- Ready.
- Unavailable.
- Failed.

### M1.3. Device management

Support:

- CPU execution.
- CUDA execution when compatible.
- Automatic device selection.

The system must not assume that CUDA is available merely because the machine has an NVIDIA GPU.

Check the actual installed framework, CUDA runtime and GPU compatibility.

If GPU execution fails, support a controlled CPU fallback where practical.

### M1.4. Image preprocessing

Implement reusable preprocessing utilities:

- File validation.
- Image decoding.
- Resolution inspection.
- Color-space conversion.
- Image resizing.
- Aspect-ratio preservation.
- EXIF orientation correction.
- Invalid-image handling.
- Large-image handling.

Never overwrite the original image.

### M1.5. Processing configuration

Support configurable:

- Maximum image dimensions.
- Maximum upload size.
- Detection confidence threshold.
- Processing timeout.
- Device preference.
- Enabled modules.

Use sensible defaults and keep configuration centralized.

### M1.6. Health endpoint

Extend the existing CV health response without breaking its current contract.

For each module, expose:

- Availability.
- Status.
- Model identifier.
- Version, if available.
- Device.
- Error reason, if unavailable.

Do not report a module as ready solely because its Python package imports successfully.

## Acceptance criteria

- CV engine has a unified service interface.
- Model availability is checked at runtime.
- CPU fallback works where supported.
- Original images remain unchanged.
- Existing Query and Batch tests still pass.
- Unavailable models are reported accurately.
- No external LLM API is required.

**Deliverable:** Working CV foundation and model registry.

---

# M2. Image Classification

**Objective:** Understand the broad visual content and category of an image.

Classification answers:

"What kind of image or visual content am I looking at?"

It does not identify the exact location of objects.

## Tasks

### M2.1. Implement image classification

Integrate a suitable local classification model.

Evaluate model suitability based on:

- Local execution.
- Accuracy.
- Model size.
- Inference speed.
- License.
- Hardware compatibility.
- Generalization across different visual styles.

Avoid choosing a model solely because it is popular.

### M2.2. Support useful classification categories

Initial categories may include:

- Character reference.
- Environment reference.
- Production shot.
- Mastershot.
- Architecture.
- Landscape.
- Indoor scene.
- Outdoor scene.
- Illustration.
- Photograph.
- Document.
- Other.

These categories should be configurable and should not be treated as guaranteed model outputs.

Where a suitable model cannot distinguish these categories reliably, use a more appropriate classification strategy rather than pretending a generic classifier understands the application's domain.

### M2.3. Multi-label classification

Allow multiple labels where appropriate.

Example:

An image may be:

- Indoor scene.
- Production shot.
- Group composition.
- Nighttime environment.

### M2.4. Classification confidence

Store:

- Predicted category.
- Confidence score.
- Model identifier.
- Alternative predictions, where available.

Low-confidence results must be marked uncertain.

### M2.5. Classification API

Expose classification through the shared visual intelligence API.

## Acceptance criteria

- Classification works on uploaded images.
- Multiple labels can be returned.
- Confidence values are available.
- Low-confidence results are not presented as facts.
- Model failures do not break the remaining pipeline.

**Deliverable:** Structured image classification evidence.

---

# M3. Object Detection

**Objective:** Identify objects and characters and determine their approximate image locations.

Detection answers:

"What objects are present, and where are they?"

## Tasks

### M3.1. Integrate a local detection model

Evaluate suitable YOLO-family or equivalent object detection models.

Select a model based on:

- Person detection.
- Common object detection.
- Accuracy.
- Local execution.
- Performance.
- Model size.
- License.
- Compatibility.

The chosen model and version must be recorded.

### M3.2. Detect relevant object classes

Initially support:

- Person.
- Animal.
- Vehicle.
- Furniture.
- Door.
- Window.
- Building.
- Other supported common objects.

Do not assume that generic object detection can identify a specific fictional character.

Character identity matching is a separate milestone.

### M3.3. Bounding-box extraction

For each detected object, extract:

- Detection ID.
- Class label.
- Confidence.
- Bounding box.
- Image width.
- Image height.
- Normalized bounding box.
- Centroid.

Bounding-box format must be explicitly defined.

Recommended canonical format:

`[x_min, y_min, x_max, y_max]`

Coordinates should be stored in original-image pixel space, with normalized coordinates also available.

### M3.4. Detection filtering

Support:

- Confidence thresholds.
- Non-maximum suppression through the selected model's supported implementation.
- Minimum object size.
- Optional class filtering.

Do not silently discard low-confidence detections. Preserve enough information to inspect uncertain cases where appropriate.

### M3.5. Detection visualization

Provide a way to display:

- Bounding boxes.
- Class labels.
- Confidence values.
- Detection identifiers.

Visualization must not modify the original image.

### M3.6. Detection API

Expose detections as structured JSON.

## Acceptance criteria

- At least one local detection model works.
- Multiple objects can be detected in one image.
- Bounding boxes map correctly to the original image.
- Confidence values are preserved.
- Visualization overlays align with the source image.
- Detection failures are isolated and reported.

**Deliverable:** Object detection engine and structured detection output.

---

# M4. Instance Segmentation

**Objective:** Identify the actual pixels belonging to individual detected objects.

Detection provides bounding boxes.

Segmentation provides pixel-level object regions.

These are not interchangeable.

## Tasks

### M4.1. Select a segmentation model

Evaluate suitable local instance segmentation approaches.

Possible candidates include:

- YOLO segmentation models.
- Mask R-CNN.
- SAM-family models.
- Other suitable local segmentation models.

Do not install multiple large models without a clear reason.

Choose based on:

- Instance separation.
- Overlapping subjects.
- Boundary quality.
- Model size.
- GPU requirements.
- Inference speed.
- License.
- Integration complexity.

### M4.2. Generate instance masks

For every segmented object, preserve:

- Instance ID.
- Associated detection ID, when available.
- Class label.
- Confidence.
- Binary mask.
- Mask dimensions.
- Bounding box.
- Area in pixels.
- Normalized area.
- Centroid.

### M4.3. Handle overlapping subjects

The system must be tested with:

- Two people standing next to each other.
- Partially overlapping characters.
- One character behind another.
- Group compositions.
- OTS compositions.
- Foreground objects partially hiding background objects.

Do not assume every visible person can be fully separated.

Where the model cannot resolve an object boundary, report uncertainty.

### M4.4. Preserve segmentation masks

Do not store large masks as unnecessarily large database JSON documents.

Evaluate appropriate storage:

- Compressed PNG masks.
- RLE encoding.
- Other compact binary representations.

Store metadata and references in PostgreSQL.

### M4.5. Segmentation visualization

Support:

- Individual instance selection.
- Mask overlays.
- Object boundary visualization.
- Original image comparison.
- Transparency adjustment.

### M4.6. Mask validation

Validate:

- Mask dimensions.
- Pixel alignment.
- Empty masks.
- Invalid masks.
- Bounding-box consistency.
- Mask-to-image coordinate mapping.

## Acceptance criteria

- Individual object masks can be generated.
- Multiple instances remain distinguishable.
- Masks align with original images.
- Mask storage is efficient.
- Overlapping-object limitations are reported.
- Missing segmentation does not prevent detection results from being returned.

**Deliverable:** Instance segmentation and mask storage.

---

# M5. Geometric Feature Extraction and Spatial Understanding

**Objective:** Preserve the geometry and spatial structure of objects inside an image.

This milestone is critical.

A bounding box alone does not capture the complete shape, orientation or spatial relationship of an object.

## Tasks

### M5.1. Extract object geometry

For each detected or segmented object, extract:

- Bounding box.
- Centroid.
- Width and height.
- Area.
- Aspect ratio.
- Contour.
- Perimeter.
- Convex hull, where useful.
- Principal orientation, where reliable.
- Normalized coordinates.

### M5.2. Extract landmarks

Evaluate MediaPipe or another suitable landmark model for:

- Human pose.
- Body keypoints.
- Face landmarks.
- Hand landmarks, if required.

Landmark availability must be tracked separately from object detection.

A person can be detected without having reliable pose landmarks.

### M5.3. Coordinate system

Define a single coordinate convention across the application.

Canonical requirements:

- Origin: top-left of the original image.
- X increases toward the right.
- Y increases downward.
- Pixel coordinates refer to original image dimensions.
- Normalized coordinates use the range 0 to 1.
- Coordinate transformations must be recorded when preprocessing changes image dimensions.

Do not mix resized-image coordinates with original-image coordinates without an explicit transformation.

### M5.4. Spatial relationships

Derive relationships such as:

- Left of.
- Right of.
- Above.
- Below.
- Overlapping.
- Inside.
- Near.
- In front of, only when supported by depth or other evidence.
- Partially occluded.

Spatial relationships must be evidence-based.

For example, bounding-box overlap alone cannot establish that one character is physically in front of another.

### M5.5. Relative composition

Calculate:

- Subject position within the frame.
- Subject size relative to the image.
- Distance from frame edges.
- Horizontal and vertical composition.
- Relative subject scale.
- Group bounding regions.
- Foreground and background candidate regions.

### M5.6. Geometry preservation

Preserve both:

1. Original extracted geometry.
2. Derived normalized geometry.

Never replace original measurements with rounded or descriptive summaries.

### M5.7. Geometry visualization

Allow inspection of:

- Contours.
- Centroids.
- Landmarks.
- Bounding boxes.
- Spatial relationships.
- Coordinate positions.

## Acceptance criteria

- Coordinates are consistent and traceable.
- Geometry maps correctly to the original image.
- Contours and landmarks can be inspected.
- Normalized measurements are available.
- Spatial relationships include evidence and confidence.
- No unsupported depth or occlusion claims are generated.

**Deliverable:** Structured geometric evidence engine.

---

# M6. Object Tracking and Identity Continuity

**Objective:** Maintain object continuity across multiple frames or images where reliable correspondence is possible.

Tracking answers:

"Is this the same detected object across different frames?"

It does not automatically answer:

"Is this the same fictional character across different scenes?"

These are different problems.

## Tasks

### M6.1. Frame-based tracking

Evaluate suitable tracking approaches:

- ByteTrack.
- DeepSORT.
- OC-SORT.
- Other appropriate local tracking algorithms.

Choose based on performance and the available detection pipeline.

### M6.2. Track identifiers

For each tracked object, preserve:

- Track ID.
- Frame ID.
- Detection ID.
- Bounding box.
- Timestamp or frame index.
- Confidence.
- Tracking status.

### M6.3. Handle tracking challenges

Test:

- Partial occlusion.
- Full temporary occlusion.
- Multiple similar-looking people.
- Fast movement.
- Scene transitions.
- Objects leaving and re-entering the frame.

Track identity must not be assumed to remain reliable after a scene transition.

### M6.4. Cross-image matching

Develop a separate matching capability for comparing detected objects across independent images.

Use a combination of:

- Visual appearance.
- Shape.
- Clothing.
- Color.
- Visual embeddings.
- Geometric characteristics.

Treat the output as a similarity-based candidate match, not a guaranteed identity.

### M6.5. Character reference matching

Future integration should allow:

- Character reference image.
- Multiple reference views.
- Character appearance features.
- Candidate production-shot matches.
- Confidence and supporting evidence.

Do not identify characters based solely on generic person detection.

### M6.6. Tracking visualization

Display:

- Track ID.
- Frame sequence.
- Bounding boxes.
- Movement path.
- Lost or uncertain tracking states.

## Acceptance criteria

- Track IDs remain stable across supported frame sequences.
- Tracking failures are explicitly reported.
- Cross-image similarity is separate from frame tracking.
- Character identity is not inferred from generic person detection.
- Occlusion and scene-transition limitations are tested.

**Deliverable:** Object tracking and candidate identity matching.

---

# M7. Visual Embeddings and Similarity Search

**Objective:** Generate numerical visual representations that allow the application to compare images, objects and reference material.

Embeddings are not geometric vectors.

An embedding represents visual characteristics in a numerical feature space.

A geometric vector represents position, shape or direction.

The system must preserve both independently.

## Tasks

### M7.1. Select embedding models

Evaluate suitable local embedding models.

Possible candidates:

- CLIP-family models.
- SigLIP-family models.
- Other suitable image embedding models.

Evaluate:

- Local execution.
- Embedding dimensions.
- Similarity quality.
- Inference performance.
- Model size.
- License.
- Compatibility with the available GPU.

### M7.2. Image embeddings

Generate embeddings for:

- Full images.
- Character reference images.
- Environment reference images.
- Production shots.
- Selected image crops.

Each embedding must reference its source asset and processing configuration.

### M7.3. Object embeddings

Where supported, generate embeddings for:

- Detected object crops.
- Segmented object regions.
- Character candidate regions.

Do not treat an embedding of an entire image as an object-specific embedding.

### M7.4. Similarity calculation

Support:

- Cosine similarity.
- Nearest-neighbor search.
- Similarity ranking.
- Configurable thresholds.

Similarity thresholds must be calibrated using actual project examples.

Do not use arbitrary thresholds as proof of identity.

### M7.5. Reference matching

Enable comparisons such as:

- Reference character versus production-shot character.
- Reference environment versus production environment.
- Similar visual compositions.
- Similar objects across images.

Results must include the matching evidence and model metadata.

### M7.6. Embedding versioning

Record:

- Model identifier.
- Model version.
- Embedding dimension.
- Preprocessing configuration.
- Source asset.
- Generation timestamp.

Changing embedding models must not silently mix incompatible vector dimensions or model spaces.

## Acceptance criteria

- Embeddings are generated locally.
- Image and object embeddings are distinguishable.
- Similarity results are reproducible.
- Model metadata is preserved.
- Similarity is not presented as guaranteed identity.
- Existing PostgreSQL configuration remains compatible.

**Deliverable:** Local embedding extraction and similarity engine.

---

# M8. Persistent Visual Evidence and Vector Storage

**Objective:** Store all visual evidence in a structured, traceable and reusable manner.

This milestone connects the visual intelligence engine to the existing database and file storage.

## Tasks

### M8.1. Design evidence data models

Inspect existing SQLAlchemy models before introducing new tables.

Propose appropriate models for:

- Visual analysis runs.
- Model execution records.
- Image classifications.
- Object detections.
- Segmentation instances.
- Geometric features.
- Landmarks.
- Tracking records.
- Visual embeddings.
- Evidence relationships.

Reuse existing asset and session models wherever appropriate.

Avoid duplicating asset records.

### M8.2. Store binary artifacts separately

Store large artifacts outside ordinary relational JSON fields.

Examples:

- Segmentation masks.
- Annotated previews.
- Depth maps.
- Large intermediate outputs.

Store artifact references, metadata and relationships in PostgreSQL.

Use the existing storage strategy where possible.

### M8.3. Integrate pgvector

Use pgvector for embedding storage and similarity search.

Requirements:

- Correct vector dimensions.
- Explicit embedding model identity.
- Similarity query support.
- Index strategy appropriate to dataset size.
- Model-version isolation.

Do not create vector indexes before understanding the actual expected data volume and query patterns.

### M8.4. Preserve provenance

Every evidence record must link to:

- Original asset.
- Analysis run.
- Model version.
- Processing configuration.
- Creation timestamp.

### M8.5. Version analysis results

If an image is reprocessed:

- Preserve the original asset.
- Create a new analysis run.
- Keep previous results available.
- Identify the active or latest result.
- Avoid accidental duplicate records.

### M8.6. Database migrations

Create incremental Alembic migrations.

Do not:

- Drop existing tables.
- Reset databases.
- Delete persistent volumes.
- Rewrite existing session history.

### M8.7. Data lifecycle

Define cleanup and retention behavior for:

- Failed processing artifacts.
- Temporary previews.
- Old analysis runs.
- Unreferenced masks.
- Orphaned embeddings.

Cleanup must never delete source assets without explicit application-level authorization.

## Acceptance criteria

- Evidence can be retrieved by asset ID.
- Every result has source traceability.
- Binary artifacts are stored efficiently.
- pgvector stores compatible embeddings.
- Reprocessing preserves historical results.
- Migrations are reversible where practical.
- Existing sessions and records remain intact.

**Deliverable:** Persistent visual evidence and vector storage.

---

# M9. Visual Comparison and QA Integration

**Objective:** Convert extracted visual evidence into useful production-shot quality checks.

This is where the visual intelligence foundation begins to create direct value for IMG QA.

## Tasks

### M9.1. Reference versus production comparison

Support comparison between:

- Character reference and production image.
- Environment reference and production image.
- Mastershot and production image.
- Expected composition and generated composition.

### M9.2. Character comparison

Compare measurable features such as:

- Visual similarity.
- Clothing and appearance.
- Shape and proportions, where supported.
- Color characteristics.
- Position and scale.
- Relevant landmarks.

Do not claim a character is incorrect simply because a generic detector finds a different number of people.

### M9.3. Environment comparison

Compare:

- Environment appearance.
- Dominant color distribution.
- Structural features.
- Recognizable objects.
- Scene composition.
- Spatial arrangement.

Distinguish between:

- Environment mismatch.
- Camera-angle difference.
- Lighting variation.
- Intentional framing changes.

### M9.4. Composition comparison

Evaluate:

- Subject position.
- Relative subject scale.
- Framing.
- Bounding-box relationships.
- Subject grouping.
- Major spatial changes.

### M9.5. Occlusion-aware QA

Support:

- Partially visible characters.
- Characters behind other characters.
- Foreground obstructions.
- Group compositions.
- OTS shots.
- Wide shots.
- Partial body framing.

Do not require every character to be fully visible in every production image.

### M9.6. Evidence-backed QA results

Each QA issue should contain:

- Issue category.
- Description.
- Source asset.
- Reference asset.
- Supporting evidence IDs.
- Relevant coordinates or masks.
- Confidence.
- Severity.
- Explanation.
- Uncertainty status.

### M9.7. Confidence-aware conclusions

Use explicit statuses:

- PASS.
- WARNING.
- NEEDS_REVIEW.
- BLOCKED.
- INCONCLUSIVE, where applicable to the existing QA contract.

Define clear rules for each status.

A missing model must not automatically produce a failure.

Insufficient evidence must not be treated as a mismatch.

### M9.8. Integrate with prompt generation

Use verified evidence to improve corrected production prompts.

For example:

- Character positioning mismatch.
- Missing environmental object.
- Incorrect relative subject scale.
- Composition inconsistency.
- Incorrect visible clothing detail.

Do not invent missing scene details.

The prompt engine must continue to respect existing deterministic six-section output requirements in Batch Studio.

## Acceptance criteria

- Reference and production assets can be compared.
- QA issues link to actual evidence.
- Uncertainty is represented explicitly.
- Group and partially occluded compositions are supported.
- Prompt corrections use extracted evidence.
- Existing Batch prompt generation continues to pass.

**Deliverable:** Evidence-backed visual QA engine.

---

# M10. Frontend Visual Intelligence Interface

**Objective:** Make visual evidence understandable and inspectable through the existing React application.

The interface should extend existing Query Studio rather than create an unrelated application.

## Tasks

### M10.1. Extend AnalysisPanel

Inspect the existing `AnalysisPanel.jsx` before changing it.

Organize visual evidence into sections:

1. Image overview.
2. Classification.
3. Object detection.
4. Segmentation.
5. Geometry.
6. Landmarks.
7. Depth.
8. Tracking.
9. Visual similarity.
10. Processing metadata.

Hide unavailable capabilities gracefully.

### M10.2. Image evidence viewer

Create an interactive image viewer supporting:

- Original image.
- Detection overlay.
- Segmentation mask overlay.
- Contour overlay.
- Landmark overlay.
- Depth visualization.
- Object selection.

Allow individual overlays to be enabled and disabled.

### M10.3. Object inspection

When a user selects an object, display:

- Class.
- Confidence.
- Bounding box.
- Centroid.
- Area.
- Segmentation status.
- Landmark information.
- Similarity information, if available.

### M10.4. Analysis status

Display:

- Queued.
- Processing.
- Completed.
- Partially completed.
- Failed.

Show which modules succeeded and which were unavailable.

### M10.5. Comparison interface

Create a reference-versus-production comparison view.

Support synchronized inspection of:

- Original images.
- Detected objects.
- Segmentation.
- Geometry.
- Similarity results.
- QA evidence.

### M10.6. Preserve existing UI behavior

Do not redesign:

- Dashboard session cards.
- Query session colors.
- Project session colors.
- Batch session colors.
- Existing upload workflows.

Keep the established Query green, Project ember and Batch amber visual identities.

## Acceptance criteria

- Users can inspect extracted evidence visually.
- Overlays align with original images.
- Object selection exposes structured details.
- Unavailable modules are clearly identified.
- Analysis status is accurate.
- Existing navigation and session behavior remain intact.

**Deliverable:** Visual Intelligence inspection interface.

---

# M11. Reliability, Performance and Deployment Validation

**Objective:** Ensure the complete visual intelligence pipeline works reliably under realistic conditions.

## Tasks

### M11.1. Automated tests

Create separate tests for:

- Image preprocessing.
- Classification.
- Detection.
- Segmentation.
- Geometry.
- Landmark extraction.
- Tracking.
- Embeddings.
- Similarity search.
- Database persistence.
- Artifact storage.
- API responses.
- Frontend integration.

### M11.2. Test dataset

Create a small controlled dataset containing:

- Single-character images.
- Multiple-character images.
- Overlapping characters.
- Group shots.
- Wide shots.
- Close-ups.
- OTS compositions.
- Indoor environments.
- Outdoor environments.
- Low-light images.
- Blurry images.
- Images with text.
- Images with partial occlusion.

Use permitted test images and document their source and expected results.

### M11.3. Performance measurement

Measure:

- Processing time per image.
- Model loading time.
- CPU utilization.
- GPU utilization.
- Peak memory usage.
- Storage requirements.
- Queue processing time.

Compare CPU and GPU performance where supported.

### M11.4. Failure testing

Test:

- Corrupted images.
- Unsupported formats.
- Oversized images.
- Missing model files.
- Out-of-memory conditions.
- Model initialization errors.
- Redis interruption.
- Database interruption.
- Failed background jobs.

### M11.5. Regression testing

Run existing application checks:

- `scripts/check_batch.py`
- `scripts/check_cv.py`
- Frontend production build.
- Existing Query integration tests.
- Existing Project integration tests, once identified.

### M11.6. Documentation

Update:

- Main README.
- CV setup instructions.
- Model installation instructions.
- GPU/CPU configuration.
- Model storage locations.
- Health endpoint documentation.
- API documentation.
- Troubleshooting guide.

### M11.7. Deployment validation

Verify:

- Docker builds.
- Services start.
- Health checks pass.
- Models load correctly.
- Persistent storage survives container restart.
- Existing database records remain available.
- Redis queue works.
- Frontend can inspect results.

## Acceptance criteria

- All implemented modules have automated tests.
- Test dataset covers difficult visual scenarios.
- Performance measurements are documented.
- Failure cases do not corrupt existing data.
- Existing workflows pass regression tests.
- Docker deployment works from a clean build without deleting persistent data.

**Deliverable:** Production-ready validation report.

---

# 6. Standard Visual Evidence Schema

All visual intelligence modules should produce structured, traceable evidence.

The following is a conceptual example, not a requirement to copy directly into the existing database schema.

```json
{
  "asset_id": "asset_123",
  "analysis_id": "analysis_456",
  "image": {
    "width": 1920,
    "height": 1080,
    "coordinate_system": "original_image_pixels"
  },
  "processing": {
    "status": "completed",
    "pipeline_version": "1.0",
    "device": "cuda",
    "modules": {
      "classification": "ready",
      "detection": "ready",
      "segmentation": "ready",
      "ocr": "unavailable"
    }
  },
  "objects": [
    {
      "object_id": "object_001",
      "class": "person",
      "confidence": 0.94,
      "bbox": {
        "x_min": 420,
        "y_min": 120,
        "x_max": 830,
        "y_max": 980
      },
      "normalized_bbox": {
        "x_min": 0.219,
        "y_min": 0.111,
        "x_max": 0.432,
        "y_max": 0.907
      },
      "centroid": {
        "x": 625,
        "y": 550
      },
      "segmentation": {
        "status": "ready",
        "artifact_ref": "mask_001"
      },
      "embedding": {
        "status": "not_generated",
        "model": null
      }
    }
  ]
}
```

Important:

- The example is illustrative.
- Confidence values must come from actual model outputs.
- Coordinates must be computed from actual images.
- Missing capabilities must be represented explicitly.
- Artifact references must point to real stored artifacts.
- Do not hardcode example values into production logic.

---

# 7. API Design Expectations

Inspect existing routes before adding new endpoints.

Prefer a consistent API structure that exposes capabilities through the existing backend architecture.

Potential endpoint responsibilities:

| Operation | Responsibility |
|---|---|
| Analyze asset | Start visual analysis |
| Get analysis | Retrieve analysis status and results |
| Get detections | Retrieve object detections |
| Get segmentation | Retrieve mask metadata |
| Get geometry | Retrieve geometric features |
| Get tracking | Retrieve tracking results |
| Get embeddings | Retrieve embedding metadata |
| Compare assets | Compare two or more visual assets |
| Get evidence | Retrieve evidence by asset or analysis |
| Rerun analysis | Start a new analysis version |
| CV health | Report available modules |

Do not add redundant endpoints if existing routes already provide equivalent functionality.

All processing-heavy operations should use the existing queue architecture where appropriate.

The API should support partial results when some optional modules fail.

---

# 8. Testing and Verification Rules

Every milestone must have its own verification checklist.

A test passing means the capability was actually executed and the expected output was checked.

Examples:

**Weak test:**

- YOLO package imports successfully.

**Strong test:**

- A known image is processed.
- At least one expected object is detected.
- Its class and confidence are returned.
- Its bounding box is within the original image dimensions.
- The result is persisted and retrieved correctly.

Another example:

**Weak test:**

- Segmentation model loads.

**Strong test:**

- Multiple objects are segmented.
- Each mask has valid dimensions.
- Masks align with the original image.
- Individual instances can be inspected.
- The stored mask can be retrieved after restarting the container.

Test reports must contain:

- Test name.
- Input.
- Expected result.
- Actual result.
- PASS / FAIL / SKIP.
- Reason for SKIP.
- Relevant logs.

Never count a skipped test as a passed test.

---

# 9. Git and Implementation Rules

The coding agent must follow these rules throughout development.

1. Start by checking Git status and current branch.
2. Do not overwrite uncommitted user changes.
3. Complete M0 before modifying production code.
4. Present the audit and implementation plan before beginning M1.
5. Implement one milestone at a time.
6. Do not silently skip tasks.
7. Run relevant tests before committing.
8. Commit each completed milestone separately.
9. Use descriptive commit messages.
10. Do not push to remote unless explicitly instructed.
11. Do not delete database volumes or persistent application data.
12. Do not rewrite existing database migrations.
13. Keep optional dependencies optional until their functionality is verified.
14. Update documentation as each milestone is completed.

If a milestone fails, fix the issue before moving forward or clearly document the blocker and obtain approval to defer it.

Do not introduce unrelated UI changes or architectural refactoring.

---

# 10. Definition of Done

The Visual Intelligence Foundation is considered complete only when the following capabilities are implemented and verified.

| Capability | Completion requirement |
|---|---|
| Image classification | Local inference and structured results |
| Object detection | Reliable detections and bounding boxes |
| Instance segmentation | Pixel-level instance masks |
| Geometry extraction | Coordinates, contours and landmarks |
| Spatial understanding | Evidence-backed relationships |
| Object tracking | Stable tracking across supported frames |
| Visual embeddings | Local image and object embeddings |
| Similarity search | Working vector similarity queries |
| Evidence persistence | Source-linked records and artifacts |
| Visual comparison | Reference-versus-production analysis |
| QA integration | Evidence-backed issues and conclusions |
| Frontend | Interactive evidence inspection |
| Reliability | Automated tests and regression checks |

A capability must not be marked complete merely because its library is installed.

---

# 11. Initial Execution Instructions for the Coding Agent

**Start with M0 only.**

Do not begin installing YOLO, segmentation models, OCR libraries or MediaPipe before the audit is complete.

Your first task is to inspect the current repository and produce:

`docs/visual-intelligence-audit.md`

Then provide a concise implementation proposal containing:

1. What already exists.
2. What is genuinely missing.
3. Which existing files and services can be reused.
4. Which dependencies should be introduced.
5. Which database changes are necessary.
6. Which APIs need to be added or extended.
7. Which milestones have dependencies.
8. Estimated implementation complexity.
9. Risks to existing workflows.
10. The recommended order of implementation.

Wait for approval before beginning M1.

**The most important constraint: build on the existing IMG QA application. Do not rebuild it, replace its architecture or compromise the working Query, Project and Batch workflows.**