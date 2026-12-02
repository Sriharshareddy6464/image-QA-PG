export const BATCH_CATEGORIES = [
  {
    id: "scripts",
    label: "Scripts",
    description: "Screenplay or structured scene script. The newest upload is the active version.",
    kinds: [
      {
        id: "screenplay_script",
        label: "Screenplay script",
        hint: "PDF · DOCX · TXT · MD",
        extensions: [".pdf", ".docx", ".txt", ".md"],
        accept: ".pdf,.docx,.txt,.md",
      },
      {
        id: "structured_script",
        label: "Structured scene script",
        hint: "JSON · XLSX · CSV",
        extensions: [".json", ".xlsx", ".csv"],
        accept: ".json,.xlsx,.csv",
      },
    ],
  },
  {
    id: "descriptions",
    label: "Character & Environment Description",
    description: "Appearance, costume, set layout and lighting definitions.",
    kinds: [
      {
        id: "character_description",
        label: "Character descriptions",
        hint: "JSON · PDF · DOCX · TXT",
        extensions: [".json", ".pdf", ".docx", ".txt", ".md"],
        accept: ".json,.pdf,.docx,.txt,.md",
      },
      {
        id: "environment_description",
        label: "Environment descriptions",
        hint: "JSON · PDF · DOCX · TXT",
        extensions: [".json", ".pdf", ".docx", ".txt", ".md"],
        accept: ".json,.pdf,.docx,.txt,.md",
      },
      {
        id: "supporting_knowledge",
        label: "Supporting knowledge",
        hint: "Extra character or environment notes",
        extensions: [".json", ".pdf", ".docx", ".txt", ".md"],
        accept: ".json,.pdf,.docx,.txt,.md",
      },
    ],
  },
  {
    id: "references",
    label: "Character & Environment References",
    description: "Identity and set reference images matched by filename.",
    kinds: [
      {
        id: "character_reference",
        label: "Character reference",
        hint: "Image named after the character",
        extensions: [".jpg", ".jpeg", ".png", ".webp"],
        accept: "image/jpeg,image/png,image/webp",
      },
      {
        id: "environment_reference",
        label: "Environment reference",
        hint: "Image named after the environment",
        extensions: [".jpg", ".jpeg", ".png", ".webp"],
        accept: "image/jpeg,image/png,image/webp",
      },
    ],
  },
  {
    id: "mastershot_excel",
    label: "Mastershot Excel",
    description: "Mastershot composition table.",
    kinds: [
      {
        id: "mastershot_excel",
        label: "Mastershot workbook",
        hint: "XLSX · CSV",
        extensions: [".xlsx", ".csv"],
        accept: ".xlsx,.csv",
      },
    ],
  },
  {
    id: "mastershot_images",
    label: "Mastershot Images",
    description: "Composition anchors for the mastershot.",
    kinds: [
      {
        id: "mastershot_image",
        label: "Mastershot image",
        hint: "JPG · PNG · WebP",
        extensions: [".jpg", ".jpeg", ".png", ".webp"],
        accept: "image/jpeg,image/png,image/webp",
      },
    ],
  },
  {
    id: "production_shots_excel",
    label: "Production Shots Excel",
    description: "Per-shot camera, framing, action and character rows.",
    kinds: [
      {
        id: "production_shots_excel",
        label: "Production shots workbook",
        hint: "XLSX · CSV",
        extensions: [".xlsx", ".csv"],
        accept: ".xlsx,.csv",
      },
    ],
  },
];

export const KIND_LABELS = Object.fromEntries(
  BATCH_CATEGORIES.flatMap((category) =>
    category.kinds.map((kind) => [kind.id, kind.label]),
  ),
);

export function acceptFor(kindId) {
  for (const category of BATCH_CATEGORIES) {
    const kind = category.kinds.find((item) => item.id === kindId);
    if (kind) return kind.accept;
  }
  return "";
}
