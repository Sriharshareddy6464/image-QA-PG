# Film knowledge library

The library lives in `backend/app/knowledge/`. It is local JSON data; importing
or searching it performs no network calls. Each topic has one file in `data/`
and each record has the same core fields:

```json
{
  "id": "close_up",
  "name": "close-up",
  "aliases": ["CU", "close up"],
  "definition": "A face or object takes much of the image area.",
  "category": "shot_sizes",
  "how_to_recognise": "Look for the subject filling much of the frame.",
  "prompt_terms": ["close-up framing", "tight view"],
  "conflicts_with": [],
  "visible_in_still": true,
  "source": null,
  "status": "draft"
}
```

Use a stable, unique snake-case `id`. Keep `aliases` for real alternate names,
abbreviations, spellings, and translations. Search normalizes case, punctuation,
underscores, and whitespace. If two different records need the same alias,
declare the normalized alias and the exact set of IDs in that file's
`ambiguities` object. Search returns every declared meaning and sets
`ambiguous: true`; it never picks one silently. Do not create an ambiguity to
hide an accidental duplicate.

Only set `status` to `checked` after confirming the term or claim from a real
source and recording that source in the entry. Use a direct source page or
document URL for public material. For a term reused from a supplied local
reference, record its path and inspect it read-only. If the source does not
support an alias or detail, leave the entry `draft`. Definitions and recognition
notes should be newly worded; keep source text out of the data.

Use `conflicts_with` for IDs that cannot both describe the same intended
choice. The loader checks every link. It also checks all required fields,
global ID uniqueness, topic files, source presence for checked records, and
unlisted alias collisions.

For uncertain Hindi or regional translations, add a `draft_aliases` mapping at
the topic-file root, for example `{"मध्यम शॉट": "shot_ms"}`. A match there is
returned only under `suggestions` with `draft_suggestion: true`; it is not an
exact result and must not be treated as a confirmed translation. A spelling
that is merely close also returns suggestions and leaves `results` empty.

Aspect-ratio records additionally store `decimal`, `common_pixel_sizes`, and
`where_used`. `aspect_ratio_for(width, height)` returns the closest known
ratio and absolute numeric difference. `exact` is true only when the ratio
matches to numerical precision. A near match such as 1376×768 may identify
16:9 as its closest format but is not called exact. Ratios outside the caller's
relative tolerance return `name: "custom"` and preserve the nearest candidate
and difference for context.

For camera movement and editing transitions, `visible_in_still` must be
`false`: one frame cannot establish a temporal action. Continuity checks also
need multiple views even when a constituent detail such as clothing or light
can be inspected in a still.

After adding entries, run:

```powershell
python backend/scripts/check_knowledge.py
```

That check loads all topic files offline, validates IDs and links, checks the
known reused vocabulary, verifies abbreviation and suggestion behavior, and
tests exact, near, and custom aspect ratios.

## Confirmed sources used in this starter set

- Adobe, [common video aspect ratios](https://www.adobe.com/au/products/firefly/discover/common-video-aspect-ratios.html) and [aspect ratios in filmmaking](https://www.adobe.com/in/creativecloud/video/discover/aspect-ratio.html).
- Sony Pictures, [IMF specification, presentation ratios](https://partnerzone.sonypictures.com/assets/downloads/Sony_Pictures_IMF_Specification_v2.1.pdf).
- Aalto University, [shot abbreviations](https://elokuvantaju.aalto.fi/english/study_material/shot/kuvakoko.jsp).
- Columbia University, [Film Language Glossary](https://filmglossary.ccnmtl.columbia.edu/term/).
- Final Draft, [screenwriting terms glossary](https://kb.finaldraft.com/hc/en-us/articles/15575065049492-Glossary-of-Screenwriting-Terms).
- User-supplied read-only local references: `camera_builder.py`, `scriptforge_agent/docs/glossary.md`, `sppg_n8n_agent/db/29_mvp_shot_types.sql`, and `img_qa-agent/backend/app/checks/prompts/definitions.py`.
