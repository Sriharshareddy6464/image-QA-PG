# QRY-1 master-shot sorting

`backend/app/services/matching/master_sort.py` sorts production images against
one to ten master images. It uses the installed frozen CLIP ViT-B/32 ONNX image
encoder and OpenCV image decoding. It does not inspect filenames or folders.
Each result includes the selected master (or `null`), status, top score,
runner-up, top-two margin, a reason, and an exact-content duplicate group when
applicable. Unreadable images produce per-image errors; exact duplicates stay
in the result list.

## Scoring and limits

The benchmark tested full-frame CLIP similarity against outer-frame CLIP
similarity. Full-frame CLIP was much stronger on this dataset, so the sorter
uses that signal. CLIP embeds the whole scene and can respond to people as well
as the set. This implementation cannot guarantee that people never influence a
match; the benchmark shows sorting performance, not causal proof that the
background alone decided each result. No additional OpenCV visual signal was
added.

There are only two master images in this evaluation, so results do not show how
the sorter behaves with a larger or more visually similar set of masters. The
held-out split is by filename-derived shot groups; the filenames are used only
to form groups and the folder labels only as the answer key. Thresholds were
selected on the tune half and evaluated once on the other half. Exact duplicate
images remain counted in the reported metrics, while groups of shot variants
are kept together across the split.

On the local dataset, tuning selected `min_score=0.60457` and
`min_margin=0.01370`. The tune half contained 36 images in 26 groups and scored
36/36; the held-out half contained 62 images in 36 groups and scored 62/62.
The held-out confusion table had 43/43 student-side, 16/16 teacher-side, and
3/3 no-match images correct. No held-out image was unsure. These numbers are a
small, single-project result and should not be treated as a general accuracy
claim.

The measured CPU cost was 0.27390 seconds per image, including the two masters,
on the machine used for this run. The benchmark reads the private dataset in
place; it does not copy or write production images.

## Running

From the repository root, with the backend requirements and local CLIP model
files installed:

```powershell
.venv\Scripts\python.exe backend\scripts\check_master_sort.py
.venv\Scripts\python.exe backend\scripts\bench_master_sort.py
```

The benchmark defaults to the local private dataset path and accepts
`--data-root`, `--min-score`, and `--min-margin`. Do not commit benchmark images
or copied model files.
