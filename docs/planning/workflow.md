# IMG QA Workflow Page
## Coding Agent Context

## 1. Objective

Add a **Workflow** page to the existing IMG QA application. This page must appear before the current **Conversation Studio** and act as the starting point for interns and team members who follow the team's AI-assisted video-creation process.

The page is a central launchpad for the team's existing resources:
- Operation manual
- Custom Gemini Gems
- n8n workflow forms
- Google Sheets datasets
- Sheet templates

Users should be able to understand the production stages and open the correct resource without searching through bookmarks or separate documents.

**Important:** The supplied resource document contains Gemini Gems, n8n forms, Google Sheets, and a Google Doc manual. It does not contain any custom GPT links. Do not invent GPT URLs or label a Gemini Gem as a GPT.

## 2. Existing Application Context

The existing product is **IMG QA**, with a working **Conversation Studio**.

Current local development URLs have been:
- Frontend: `http://localhost:5173`
- Backend: `http://127.0.0.1:8000`

The current Conversation Studio includes:
- Production context sidebar
- Original generation prompt
- Character, environment, mastershot, and generated-image references
- Conversational production QA
- QA reports and corrected prompts

The requested change is an additional navigation/workflow page. It is not a replacement for Conversation Studio.

## 3. Expected User Journey

The intended high-level journey is:

1. User opens IMG QA.
2. User lands on the **Workflow** page.
3. User follows the production stages and opens the relevant Gem, n8n form, dataset, manual, or sheet template.
4. User generates or prepares the required production assets using the team's existing tools.
5. User opens **Conversation Studio** when they need to inspect references, review generated images, ask production questions, or perform visual QA.
6. User can move between Workflow and Conversation Studio without losing the current session unnecessarily.

The stage order below is a practical presentation of the supplied resource categories. The source document lists the resources but does not provide a detailed step-by-step SOP or define every dependency between them. Do not add unsupported production rules.

## 4. Page Structure

### Header

Keep the existing IMG QA visual identity and dark visual theme.

Navigation:
- **Workflow** (new page)
- **Conversation Studio** (existing page)

The Workflow page should be the default landing page when the application is opened.

### Main heading

**Production Workflow**

Suggested supporting text:

"Follow the team's AI-assisted production process. Open the tools, forms, datasets, and templates required at each stage."

### Workflow sections

Display the sections in this order.

#### Stage 0: Operation Manual

Purpose: Give interns access to the team's operating instructions before starting.

Resource:
- **Gem Manual** → [Open Manual](https://docs.google.com/document/d/1poVCbA5nd7Djx8GPTR_73dGCfQ53C_d1NJA5GNMZ9l0/edit?usp=sharing)

#### Stage 1: Character & Environment Generation

Purpose: Access the Gems used for character and environment generation.

Resources:
- **Character & Environment Gen** → [Open Gem](https://gemini.google.com/gem/1BbVmpxNR0tlHQfipqCOXj51PyzpSX_44?usp=sharing)
- **Character & Environment Gen v3** → [Open Gem](https://gemini.google.com/gem/1QzDNeIm3g4_-5mFylAwBK7u1wVQA9WkM?usp=sharing)

#### Stage 2: Master Shot & Production Shot

Purpose: Access the Gems, input forms, and datasets associated with master-shot and production-shot generation.

Resources:
- **Master Shot Gem** → [Open Gem](https://gemini.google.com/gem/1DoNtv_GpWm8ht_uX_gI7UJlkK2BL0bdY?usp=sharing)
- **Production Shot Gem** → [Open Gem](https://gemini.google.com/gem/1eoEeP5vTlkKSTr6_igY2-KVIq0rWDYax?usp=sharing)
- **Master Shot n8n Form** → [Open Form](https://artificialcreatex.app.n8n.cloud/form/master-shot-gen)
- **Production Shot n8n Form** → [Open Form](https://artificialcreatex.app.n8n.cloud/form/production-shot-from-v6)
- **Master Shot Dataset** → [Open Dataset](https://docs.google.com/spreadsheets/d/11rDq9clOxvDIj87qwhhNqHC04esb9YTvlHZB81s0Lh8/edit?usp=sharing)
- **Production Shot Dataset** → [Open Dataset](https://docs.google.com/spreadsheets/d/1xSLo4hXKS8jc5_KrsCDAmFokOALCKqF8ZXvGD8XpGro/edit?usp=sharing)

#### Stage 3: Audio Generation

Purpose: Access the dialogue and voice preparation Gems, audio-generation form, and dataset.

Resources:
- **ElevenLabs Character Voice Prompts Gen** → [Open Gem](https://gemini.google.com/gem/1i2cuiWWwYcX02kiPeWN5wWurMJJAqspb?usp=sharing)
- **ElevenLabs Dialogue Compiler Gen** → [Open Gem](https://gemini.google.com/gem/1YSCW3rj7zu5ji6j_VP1WNfFdwjdBcfjc?usp=sharing)
- **Dialogue Audio Generation n8n Form** → [Open Form](https://artificialcreatex.app.n8n.cloud/form/8cbda56d-670c-44c4-b36a-f1aa1f72078c)
- **Dialogue Audio Dataset** → [Open Dataset](https://docs.google.com/spreadsheets/d/19HzMG8P9woJATdEc1T7V4Yz5W0la22crUyoGQTp-MlE/edit?usp=sharing)

#### Stage 4: Video Generation

Purpose: Access the action-video generation form and review the corresponding result datasets.

Resources:
- **Action Video Generation n8n Form** → [Open Form](https://artificialcreatex.app.n8n.cloud/form/baf60240-51a5-4a00-b75e-dada6de5f8b2)
- **Success Dataset** → [Open Dataset](https://docs.google.com/spreadsheets/d/1Ti9_8jeZwBTRnyZJFv8FR09VcvAfrIctS5L27bLCqEM/edit?usp=sharing)
- **Skip Dataset** → [Open Dataset](https://docs.google.com/spreadsheets/d/1rD090nxdULhFeuM-H9Eh886gMSbFFZnnfZNmy71-Qhg/edit?usp=sharing)
- **Failure Dataset** → [Open Dataset](https://docs.google.com/spreadsheets/d/1JUZth7xuYHtIvyPq4BnRrXJE8ziwVx6O-sVgbXF6fEI/edit?usp=sharing)

Show Success, Skip, and Failure as three distinct dataset links. Do not combine them into one generic dataset link.

#### Reference: Sheet Formats

Purpose: Give users quick access to the team's spreadsheet formats.

Resources:
- **Character Sheet** → [Open Sheet](https://docs.google.com/spreadsheets/d/18RVKCtZfOv6UBoD15lj3qRr-odivD_XJioPbj5g2V6c/edit?usp=sharing)
- **Action Shot Sheet** → [Open Sheet](https://docs.google.com/spreadsheets/d/17ka8N_erR6WQnzhUTSJr7_AtnhbC9KEXOejeDeudDKk/edit?usp=sharing)

#### Final action: Open IMG QA Conversation Studio

At the bottom of the workflow page, provide a clear primary action:

**Open Conversation Studio**

Supporting text:
"Review your production references and generated images, ask visual QA questions, compare shots, and request a QA report or corrected prompt."

This action must navigate to the existing Conversation Studio, not open an external URL.

## 5. UI / UX Requirements

- Reuse the existing app's dark theme, typography, spacing, accent color, and visual language.
- Make the workflow page clean, readable, and suitable for interns using it as a checklist/launchpad.
- Present each stage as a distinct section or card.
- Each resource must have a clear title and resource type label: `Manual`, `Gem`, `Form`, `Dataset`, or `Sheet`.
- Use descriptive action text such as **Open Gem**, **Open Form**, **Open Dataset**, and **Open Sheet**.
- External resources should open in a new browser tab and use safe link attributes (`target="_blank"` and `rel="noopener noreferrer"`).
- Keep the links visible and easy to identify. Avoid hiding important resources behind complex menus.
- Make the page responsive for desktop and mobile.
- Provide a clear navigation route back to Conversation Studio.
- Do not imply that a resource is completed, verified, or mandatory unless that is established by the source material.
- Do not show fake progress, completion percentages, checkmarks, or status indicators. This is a resource navigation page, not yet a workflow execution tracker.

## 6. Navigation and Routing Requirements

- Make Workflow the default route/landing page.
- Preserve the existing Conversation Studio route and all its functionality.
- Add a visible navigation item or button for switching between Workflow and Conversation Studio.
- Do not break existing session recovery, conversation history, image uploads, or QA report rendering.
- If the app currently opens Conversation Studio at `/`, move that view to a dedicated route (for example `/studio`) and render Workflow at `/`.
- Use the project's existing routing solution if one is already installed. Do not add a routing library unnecessarily.
- Preserve current API configuration and backend endpoints. The Workflow page is primarily frontend navigation and should not require new backend APIs.

## 7. Implementation Constraints

This is a focused UI addition. Do not redesign or rewrite the application.

Before coding:
1. Inspect the current frontend structure and routing.
2. Identify the existing Conversation Studio entry component and preserve it.
3. Identify the shared header/theme components that can be reused.
4. Check how the app currently restores an active session.

Implementation:
- Add a dedicated Workflow page/component.
- Add the navigation and route changes with minimal edits.
- Keep all external resource URLs in one maintainable data structure or configuration file rather than scattering them through JSX.
- Use the exact URLs in this document.
- Do not add backend endpoints, a database, authentication, or workflow execution logic for this task.
- Do not change the existing QA pipeline or Gemini integration.
- Do not remove or rename existing features.

## 8. Acceptance Criteria

The task is complete when:

1. Opening the app lands on the Workflow page.
2. All five workflow areas are visible:
   - Operation Manual
   - Character & Environment Generation
   - Master Shot & Production Shot
   - Audio Generation
   - Video Generation
3. Sheet Formats are available as a separate reference section.
4. Every supplied resource link is present and points to its exact URL.
5. Success, Skip, and Failure datasets are separate links.
6. External links open in a new tab.
7. The Conversation Studio can be opened from the Workflow page.
8. The existing Conversation Studio still works as before.
9. Existing session recovery and API connectivity are not broken.
10. The page is responsive and visually consistent with IMG QA.
11. No custom GPT links are fabricated. If GPT links are supplied later, add them as a separate resource type/category.

## 9. Out of Scope

Do not implement these unless requested separately:
- Embedding Gemini Gems or n8n forms inside IMG QA.
- Executing the external workflows from IMG QA.
- Tracking intern progress or task completion.
- User accounts, roles, or permissions.
- Database persistence or workflow analytics.
- Adding new custom GPTs.
- Changing the existing Conversation Studio or QA model behavior.

## 10. Coding Agent Final Report

After implementation, report:
- Files created or modified.
- Routes added or changed.
- Confirmation that every external link was included.
- Confirmation that the existing Conversation Studio remains functional.
- Build/test commands run and their actual results.
- Any links that could not be verified or any implementation limitations.

Do not claim tests passed unless they were actually executed.
