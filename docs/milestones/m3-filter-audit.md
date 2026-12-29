# M3.4 Detection Filtering Audit

Reviewed against `docs/planning/visioninteligence.md` M3.4 and `docs/milestones/m3-implementation-plan.md` §5. No filtering code change was needed: the M3.3 implementation already covers each item below.

| Requirement | Code location | Test | Result |
|---|---|---|---|
| Keep candidates at the configured floor, then apply the acceptance threshold | `backend/app/services/cv/detector.py`: `_decode_candidates` and `_postprocess` (candidate selection and `below_threshold`) | `backend/scripts/check_detection.py`: threshold/candidate accounting checks | Implementation present; execution result recorded in `docs/milestones/m3-closure.md` |
| Run class-aware NMS and record its configured IoU and counts | `detector.py`: `_class_aware_nms`, `_provenance`, `_thresholds`, `_postprocess` | `check_detection.py`: provenance, threshold and NMS accounting checks | Implementation present; execution result recorded in `docs/milestones/m3-closure.md` |
| Apply minimum box size in original source pixels | `detector.py`: `_postprocess` maps through `preprocess.to_source_bbox` before `below_min_size` | `check_detection.py`: source coordinate and filter-reason assertions | Implementation present; execution result recorded in `docs/milestones/m3-closure.md` |
| Apply optional class allowlist and denylist | `detector.py`: `_thresholds` and `_postprocess` (`class_filtered`) | `check_detection.py`: class-filter reason/accounting assertions | Implementation present; execution result recorded in `docs/milestones/m3-closure.md` |
| Preserve all applicable rejection reasons on each rejected box | `detector.py`: `_postprocess` appends degenerate, confidence, size and class reasons independently | `check_detection.py`: filtered item/reason checks | Implementation present; execution result recorded in `docs/milestones/m3-closure.md` |
| Cap accepted detections and preserve overflow with a truncated count/reason | `detector.py`: `_postprocess` (`truncated_by_max_detections`) | `check_detection.py`: max-cap and truncation accounting assertions | Implementation present; execution result recorded in `docs/milestones/m3-closure.md` |
| Count only accepted person boxes in person totals | `detector.py`: accepted `by_group` and `person_count` calculation | `check_detection.py`: `counts.total/person` against accepted objects | Implementation present; execution result recorded in `docs/milestones/m3-closure.md` |

The model architecture itself suppresses boxes before application filters; `accounting.nms_suppressed` makes that loss visible. Below-floor raw slots are also counted separately in `accounting.below_candidate_floor`; the detector cannot preserve coordinates for those slots because they are below its configured candidate boundary.
