export const PROJECT_CATEGORIES = [
  {
    id: "screenplay",
    label: "Screenplay Script",
    description: "Original screenplay or dialogue/script document.",
    extensions: [".pdf", ".docx", ".txt", ".md"],
  },
  {
    id: "structured_scene_script",
    label: "Structured Scene Script",
    description: "Scene-wise structured script data.",
    extensions: [".json", ".xlsx", ".csv"],
  },
  {
    id: "knowledge_file",
    label: "Knowledge File",
    description: "Characters, prompts and reference links for the production.",
    extensions: [".json", ".xlsx", ".csv", ".md", ".pdf"],
  },
  {
    id: "shot_division",
    label: "Shot Division",
    description: "Breakdown of a scene into individual shots.",
    extensions: [".xlsx", ".csv", ".pdf", ".docx", ".json"],
  },
  {
    id: "mastershot_prompts",
    label: "Mastershot Excel",
    description: "Spreadsheet containing mastershot prompts.",
    extensions: [".xlsx", ".csv"],
  },
  {
    id: "production_shot_prompts",
    label: "Production Shots Excel",
    description: "Spreadsheet containing production-shot prompts.",
    extensions: [".xlsx", ".csv"],
  },
];
