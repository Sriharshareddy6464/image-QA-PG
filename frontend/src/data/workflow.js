export const RESOURCE_ACTIONS = {
  Manual: "Open Manual",
  Gem: "Open Gem",
  Form: "Open Form",
  Dataset: "Open Dataset",
  Sheet: "Open Sheet",
};

export const WORKFLOW_STAGES = [
  {
    id: "operation-manual",
    stage: "Stage 0",
    title: "Operation Manual",
    purpose: "Give interns access to the team's operating instructions before starting.",
    resources: [
      {
        type: "Manual",
        title: "Gem Manual",
        url: "https://docs.google.com/document/d/1poVCbA5nd7Djx8GPTR_73dGCfQ53C_d1NJA5GNMZ9l0/edit?usp=sharing",
      },
    ],
  },
  {
    id: "character-environment",
    stage: "Stage 1",
    title: "Character & Environment Generation",
    purpose: "Access the Gems used for character and environment generation.",
    resources: [
      {
        type: "Gem",
        title: "Character & Environment Gen",
        url: "https://gemini.google.com/gem/1BbVmpxNR0tlHQfipqCOXj51PyzpSX_44?usp=sharing",
      },
      {
        type: "Gem",
        title: "Character & Environment Gen v3",
        url: "https://gemini.google.com/gem/1QzDNeIm3g4_-5mFylAwBK7u1wVQA9WkM?usp=sharing",
      },
    ],
  },
  {
    id: "master-production-shot",
    stage: "Stage 2",
    title: "Master Shot & Production Shot",
    purpose:
      "Access the Gems, input forms, and datasets associated with master-shot and production-shot generation.",
    resources: [
      {
        type: "Gem",
        title: "Master Shot Gem",
        url: "https://gemini.google.com/gem/1DoNtv_GpWm8ht_uX_gI7UJlkK2BL0bdY?usp=sharing",
      },
      {
        type: "Gem",
        title: "Production Shot Gem",
        url: "https://gemini.google.com/gem/1eoEeP5vTlkKSTr6_igY2-KVIq0rWDYax?usp=sharing",
      },
      {
        type: "Form",
        title: "Master Shot n8n Form",
        url: "https://artificialcreatex.app.n8n.cloud/form/master-shot-gen",
      },
      {
        type: "Form",
        title: "Production Shot n8n Form",
        url: "https://artificialcreatex.app.n8n.cloud/form/production-shot-from-v6",
      },
      {
        type: "Dataset",
        title: "Master Shot Dataset",
        url: "https://docs.google.com/spreadsheets/d/11rDq9clOxvDIj87qwhhNqHC04esb9YTvlHZB81s0Lh8/edit?usp=sharing",
      },
      {
        type: "Dataset",
        title: "Production Shot Dataset",
        url: "https://docs.google.com/spreadsheets/d/1xSLo4hXKS8jc5_KrsCDAmFokOALCKqF8ZXvGD8XpGro/edit?usp=sharing",
      },
    ],
  },
  {
    id: "audio-generation",
    stage: "Stage 3",
    title: "Audio Generation",
    purpose:
      "Access the dialogue and voice preparation Gems, audio-generation form, and dataset.",
    resources: [
      {
        type: "Gem",
        title: "ElevenLabs Character Voice Prompts Gen",
        url: "https://gemini.google.com/gem/1i2cuiWWwYcX02kiPeWN5wWurMJJAqspb?usp=sharing",
      },
      {
        type: "Gem",
        title: "ElevenLabs Dialogue Compiler Gen",
        url: "https://gemini.google.com/gem/1YSCW3rj7zu5ji6j_VP1WNfFdwjdBcfjc?usp=sharing",
      },
      {
        type: "Form",
        title: "Dialogue Audio Generation n8n Form",
        url: "https://artificialcreatex.app.n8n.cloud/form/8cbda56d-670c-44c4-b36a-f1aa1f72078c",
      },
      {
        type: "Dataset",
        title: "Dialogue Audio Dataset",
        url: "https://docs.google.com/spreadsheets/d/19HzMG8P9woJATdEc1T7V4Yz5W0la22crUyoGQTp-MlE/edit?usp=sharing",
      },
    ],
  },
  {
    id: "video-generation",
    stage: "Stage 4",
    title: "Video Generation",
    purpose:
      "Access the action-video generation form and review the corresponding result datasets.",
    resources: [
      {
        type: "Form",
        title: "Action Video Generation n8n Form",
        url: "https://artificialcreatex.app.n8n.cloud/form/baf60240-51a5-4a00-b75e-dada6de5f8b2",
      },
      {
        type: "Dataset",
        title: "Success Dataset",
        url: "https://docs.google.com/spreadsheets/d/1Ti9_8jeZwBTRnyZJFv8FR09VcvAfrIctS5L27bLCqEM/edit?usp=sharing",
      },
      {
        type: "Dataset",
        title: "Skip Dataset",
        url: "https://docs.google.com/spreadsheets/d/1rD090nxdULhFeuM-H9Eh886gMSbFFZnnfZNmy71-Qhg/edit?usp=sharing",
      },
      {
        type: "Dataset",
        title: "Failure Dataset",
        url: "https://docs.google.com/spreadsheets/d/1JUZth7xuYHtIvyPq4BnRrXJE8ziwVx6O-sVgbXF6fEI/edit?usp=sharing",
      },
    ],
  },
];

export const SHEET_FORMATS = [
  {
    type: "Sheet",
    title: "Character Sheet",
    url: "https://docs.google.com/spreadsheets/d/18RVKCtZfOv6UBoD15lj3qRr-odivD_XJioPbj5g2V6c/edit?usp=sharing",
  },
  {
    type: "Sheet",
    title: "Action Shot Sheet",
    url: "https://docs.google.com/spreadsheets/d/17ka8N_erR6WQnzhUTSJr7_AtnhbC9KEXOejeDeudDKk/edit?usp=sharing",
  },
];
