# QRY-1b background based master sorting

`backend/app/services/matching/master_sort.py` detects people with the
installed YOLOX-Nano ONNX detector, grows each person box by 10%, masks the
grown rectangles, then compares the remaining pixels. It does not use file or
folder names as matching evidence. A detector failure or less than 15% visible
background returns `unsure`; unreadable input returns a per-image `error`.
Exact duplicate inputs remain in the returned result list and are reported.

## Signals measured

The benchmark keeps shot variants in the same tune/test group. Five production
files were identified as perceptual copies of the two shot masters using a
pHash distance of at most 4 bits plus resized pixel MSE at most 400; these files
were excluded from scores. The extra MSE check avoids excluding merely similar
shots based on pHash alone. Folder labels were used only as the answer key.

The user-reported QRY-1 baseline was 93/98 with the two shot masters (four
unsure and one no-match) and 32/98 with the empty-room references, including 22
student-side shots sent to the teacher side. The QRY-1 implementation's own
first run had reported 98/98 with the shot masters; it used full-frame CLIP and
did not remove people.

On the QRY-1b held-out groups, each candidate below used its own score and
margin thresholds selected from tune groups only:

| Signal | Two shot masters: right / wrong / unsure / no-match | Empty rooms: right / wrong / unsure / no-match |
| --- | ---: | ---: |
| CLIP after inpainting expanded person boxes | 50 / 5 / 3 / 8 | 22 / 34 / 2 / 36 |
| Global Lab background histogram | 48 / 10 / 0 / 7 | 47 / 11 / 0 / 10 |
| ORB matches verified by RANSAC | 31 / 27 / 0 / 27 | 20 / 38 / 0 / 38 |
| Lab wall/floor histograms, 75%/25% | 58 / 0 / 0 / 3 | 47 / 9 / 2 / 7 |

The service uses the Lab wall/floor signal because it was the strongest
background-only candidate on both reference sets. The fixed shared limits are
`min_score=0.88` and `min_margin=0.015`. They are intentionally more cautious
than the tune-selected Lab limits (0.87241/0.00184 for shot masters and
0.88000/0.00200 for empty rooms), so low-margin predictions become `unsure`.

With those shared limits, held-out results were:

| Reference set | Right | Wrong | Unsure | No-match | Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| Two shot masters | 50 | 0 | 8 | 3 | 58 |
| Empty rooms | 34 | 4 | 20 | 7 | 58 |

The empty-room result is still poor for production use. Four held-out
student-side shots fell below the score threshold and returned no-match; five
other student shots had close or wrong teacher-side Lab comparisons and are
unsure with the stricter margin. A likely limitation is that a global color
histogram does not preserve where a window, poster, wall, or board appears, and
different cuts from one classroom can share similar colors. CLIP background
and ORB+RANSAC were measured and did worse on this split. The swap test below
checks whether the retained signal follows a changed background.

## Swap test and limits

For each unique person-bearing shot group, the benchmark made an in-memory
composite from one detected person's grown-box crop over the opposite empty
room. No composite or production image is written. With the shared limits, 45
composites followed the destination background, 0 were wrong, and 7 were
unsure. The unsure cases were:

- `Amir_s_Images\Image Amir  (1).png` — `background_runner_up_too_close`
- `Amir_s_Images\Scene2_Amir_007_UP(1).png` — `background_runner_up_too_close`
- `Arun_s_Images\Scene2_Arun_005_UP(1).png` — `background_runner_up_too_close`
- `Deepti_s_Images\Scene2_Deepti_008_UP(1).png` — `background_runner_up_too_close`
- `Sania_s_Images\Scene2_Shreya_10_UP(1).png` — `background_runner_up_too_close`
- `Sania_s_Images\Shreya.png` — `background_runner_up_too_close`
- `Sania_s_Images\Shreya_expression.jpeg` — `background_runner_up_too_close`

The swap result supports that the measured signal can follow the room when the
room changes. It does not establish robust place recognition across arbitrary
camera positions. YOLOX uses rectangular boxes, so missed detections or people
outside the boxes can still affect the remaining pixels. There are only two
references per set, all from one project. The empty-room held-out errors and
unsures show the current color representation cannot always tell which side of
the same classroom a shot belongs to.

## Running

From the repository root with local YOLOX and CLIP artifacts installed:

```powershell
.venv\Scripts\python.exe backend\scripts\check_master_sort.py
.venv\Scripts\python.exe backend\scripts\bench_master_sort.py
```

The benchmark defaults to the private local dataset path and accepts
`--data-root`. It only reads dataset files; pHash copy checks, person detection,
feature extraction, and swap composites run in memory.
