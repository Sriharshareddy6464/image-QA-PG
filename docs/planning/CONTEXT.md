# IMG QA: MVP Implementation Blueprint

We're going to build IMG QA as a small, independent AI application.

The objective is straightforward:

Given the production references, original generation prompt and
generated image, identify deviations, explain what went wrong, and
produce a corrected prompt.

I recommend building this in small working milestones. We should have
something usable as early as possible rather than spending time
designing a large architecture.

## 1. Freeze the MVP requirements

### IMG QA

**IMAGE QUERY ASSISTANT**

**Inputs** - Character reference sheet (required) - Environment
reference sheet (required) - Mastershot reference (required) - Original
generation prompt (required) - Generated production image (required)

**Processing** - Analyze all five inputs. - Extract intended production
requirements. - Compare intended vs actual output. - Identify and
prioritize deviations. - Generate corrective instructions.

**Outputs**

**QA report**

Issues, evidence, severity and explanations.

**Corrected prompt**

Ready to copy into an image generator.

**Important MVP boundary:** IMG QA will not generate or edit images. It
only evaluates and recommends corrections.

## 2. Technology stack

I would choose this stack:

  Component    Technology                Responsibility
  ------------ ------------------------- ----------------------------
  Frontend     React + Vite              User interface
  Styling      Tailwind CSS              Interface design
  Backend      Python + FastAPI          API and processing
  AI engine    Gemini multimodal API     Image and prompt analysis
  Validation   Pydantic                  Structured AI response
  Storage      Local temporary storage   Uploaded images
  Database     Not required initially    No persistent projects yet

**Why Gemini initially?**

The core task requires feeding multiple images and text into one
multimodal analysis request. Using an existing vision-capable API avoids
building and maintaining a custom vision model.

You can later replace the AI provider with a local Ollama vision model
or another API without changing the frontend.

**Architecture:**

``` text
React frontend
    Upload + prompt form + QA dashboard
             |
             | HTTP multipart request
             v
FastAPI backend
    File validation + request orchestration
             |
             v
Multimodal AI
    Reference analysis + output comparison + correction
             |
             v
Structured JSON response
    QA findings + corrected prompt
             |
             v
React QA dashboard
    Display findings and copy corrected prompt
```

## 3. Design the user workflow

The application should have one primary screen, not multiple complicated
pages.

**IMG QA Studio**

**New analysis**

**STEP 01 · PRODUCTION REFERENCES**

-   Character: Upload image
-   Environment: Upload image
-   Mastershot: Upload image

**STEP 02 · ORIGINAL GENERATION PROMPT**

Paste your original prompt here...

Example:

> A girl standing beside her bed, wearing her cream-colored outfit,
> looking towards the bedroom door. Medium-wide cinematic shot, warm
> morning lighting...

**STEP 03 · GENERATED OUTPUT**

Upload generated image.

Production image to evaluate.

**Analyze production image**

The user should be able to complete the entire workflow without
navigating away from this page.

## 4. Backend implementation

This is the heart of IMG QA.

Build one main endpoint first:

`POST /api/qa/analyze`

It receives:

  Field                   Type     Required
  ----------------------- -------- ----------
  character_reference     Image    Yes
  environment_reference   Image    Yes
  mastershot_reference    Image    Yes
  original_prompt         String   Yes
  generated_image         Image    Yes

The backend performs four operations:

-   Validate uploaded files and prompt.
-   Prepare the images and send them to the multimodal model.
-   Validate the returned JSON.
-   Send the structured result to React.

You don't need separate microservices, queues, Redis or a database for
this version.

### Suggested project structure

``` text
img-qa/
│
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   │   ├── ReferenceUploader.jsx
│   │   │   ├── PromptInput.jsx
│   │   │   ├── OutputUploader.jsx
│   │   │   ├── QAReport.jsx
│   │   │   └── CorrectedPrompt.jsx
│   │   │
│   │   ├── pages/
│   │   │   └── Studio.jsx
│   │   │
│   │   ├── services/
│   │   │   └── qaApi.js
│   │   │
│   │   └── App.jsx
│   │
│   └── package.json
│
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── routes/
│   │   │   └── qa.py
│   │   ├── services/
│   │   │   ├── vision.py
│   │   │   └── prompt_builder.py
│   │   ├── schemas/
│   │   │   └── qa_schema.py
│   │   └── prompts/
│   │       └── qa_instructions.txt
│   │
│   ├── requirements.txt
│   └── .env
│
└── README.md
```

Keep this structure. Don't introduce additional folders until there's a
real need.

## 5. Design the AI analysis logic

I recommend a two-stage reasoning process inside one API request.

### Stage A: Understand the intended scene

The AI receives:

-   Character sheet
-   Environment sheet
-   Mastershot
-   Original generation prompt

It extracts the production requirements.

For example:

``` json
{
  "character": {
    "hair": "black ponytail",
    "outfit": "cream-colored skirt",
    "identity": "young female character"
  },
  "environment": {
    "location": "bedroom",
    "required_objects": [
      "bed",
      "wardrobe",
      "bedside lamp"
    ]
  },
  "composition": {
    "shot_type": "medium-wide",
    "camera_angle": "eye-level",
    "subject_position": "left side"
  },
  "instructions": [
    "Preserve character identity",
    "Maintain warm morning lighting"
  ]
}
```

This is an illustrative extraction, not a fixed set of fields for every
scene.

### Stage B: Evaluate the generated image

Now compare the generated image against the extracted requirements.

For each requirement, the model should determine:

-   Does it match?
-   Does it partially match?
-   Is it missing?
-   Is there a contradiction?
-   Is there insufficient visual evidence?

The last option matters. AI should not confidently invent an error when
an object is simply hidden outside the camera frame.

### QA response schema

Use a consistent JSON contract:

``` json
{
  "status": "needs_revision",
  "summary": "Several production inconsistencies detected.",
  "score": null,
  "checks": [
    {
      "category": "character",
      "item": "Outfit",
      "status": "failed",
      "severity": "high",
      "expected": "Cream-colored skirt",
      "observed": "Blue-colored outfit",
      "explanation": "Outfit differs from character reference."
    },
    {
      "category": "environment",
      "item": "Bedside lamp",
      "status": "partial",
      "severity": "medium",
      "expected": "Lamp visible beside bed",
      "observed": "Not clearly visible",
      "explanation": "The required object cannot be confirmed."
    }
  ],
  "correction_strategy": [
    "Restore the original cream-colored outfit",
    "Preserve the bedroom layout"
  ],
  "corrected_prompt": "..."
}
```

I would initially keep `score` null. Add numerical scoring only after
you establish a consistent evaluation method and test it. A made-up
72/100 score creates false precision.

## 6. Build the master AI instruction

This is the initial instruction I would give your vision model.

``` text
ROLE:
You are IMG QA, an AI visual production supervisor
for AI-generated filmmaking scenes.

INPUTS:
1. Character reference sheet
2. Environment reference sheet
3. Mastershot reference
4. Original generation prompt
5. Generated production image

OBJECTIVE:
Evaluate whether the generated image follows the
provided references and original prompt.

ANALYSIS RULES:

1. Extract character identity, appearance and clothing.
2. Extract environment layout and required objects.
3. Extract mastershot composition, framing and camera angle.
4. Understand the original generation instructions.
5. Compare the generated image against these requirements.
6. Identify missing, altered, incorrect or unexpected elements.
7. Distinguish actual errors from acceptable artistic variations.
8. Do not invent visual details that cannot be verified.
9. Mark uncertain findings as inconclusive.
10. Explain every detected deviation.

PRIORITY:
- Explicit prompt instructions take precedence.
- Character sheet governs character identity.
- Environment sheet governs environmental continuity.
- Mastershot governs intended composition.
- Explicit artistic instructions may override reference details.

OUTPUT:
Return valid JSON following the defined QA schema.

CORRECTED PROMPT RULES:
- Preserve everything that is already correct.
- Correct only identified deviations.
- Maintain original scene intent and artistic style.
- Do not unnecessarily rewrite the entire scene.
- Avoid introducing new objects or actions.
- Make corrections specific and actionable.
```

One important engineering detail: this prompt is your starting point,
not a guarantee of correct reasoning. We will evaluate its output
against known test cases and refine it.

## 7. Frontend QA report

Once the backend returns JSON, React displays the report.

I recommend four sections:

**Production QA Report**

**Needs revision**

*DEMO REPORT · ILLUSTRATIVE DATA*

  Check                     Result
  ------------------------- ---------
  Character consistency     Pass
  Environment consistency   Partial
  Camera composition        Fail
  Prompt adherence          Pass

**Detected issues**

**Outfit mismatch · High**

The character's clothing does not match the reference sheet.

**Missing environment object · Medium**

The bedside lamp cannot be confirmed in the generated frame.

**Camera mismatch · High**

The generated framing differs from the intended mastershot.

**Corrected generation prompt**

> Restore the character's original cream-colored outfit. Preserve the
> existing hairstyle, facial identity and pose. Restore the missing
> bedside lamp where visible in the intended composition. Adjust the
> camera framing to match the mastershot while maintaining the original
> lighting and artistic style.

**Copy prompt**

**Ready for another generation attempt**

Eventually, you can add a regenerate-and-recheck button, but leave that
outside the first version.

## 8. Development milestones

Here is the actual implementation sequence I would follow.

### IMG QA development checklist

Complete one milestone before starting the next.

**Milestone 1: Frontend** - \[ \] Create React + Vite project - \[ \]
Build five input fields - \[ \] Add image previews - \[ \] Add original
prompt textarea - \[ \] Implement Analyze button

**Milestone 2: Backend** - \[ \] Create FastAPI project - \[ \]
Implement `/api/qa/analyze` - \[ \] Accept three references and
generated image - \[ \] Validate uploaded files - \[ \] Connect
multimodal AI API

**Milestone 3: AI engine** - \[ \] Create master QA instruction - \[ \]
Implement reference extraction and comparison - \[ \] Enforce structured
JSON output - \[ \] Validate output using Pydantic - \[ \] Generate
corrective prompt

**Milestone 4: Integration** - \[ \] Connect React to FastAPI - \[ \]
Display QA findings - \[ \] Display severity and explanations - \[ \]
Add corrected prompt copy button - \[ \] Handle API errors and loading
states

**Milestone 5: Testing** - \[ \] Test character mismatch - \[ \] Test
environment mismatch - \[ \] Test composition mismatch - \[ \] Test
prompt contradiction - \[ \] Test a fully correct production image

## 9. Test cases before calling it an MVP

You need at least these 10 scenarios:

  -----------------------------------------------------------------------
  Test                    Input problem           Expected result
  ----------------------- ----------------------- -----------------------
  01                      Everything matches      Pass

  02                      Wrong hairstyle         Character error

  03                      Wrong clothing          Character error

  04                      Missing furniture       Environment error

  05                      Wrong background        Environment error

  06                      Incorrect camera angle  Composition error

  07                      Wrong subject           Composition error
                          positioning             

  08                      Prompt says daytime,    Prompt adherence error
                          output is nighttime     

  09                      Extra unwanted          Unrequested element
                          character               

  10                      Reference object hidden Inconclusive, not
                          outside frame           automatic failure
  -----------------------------------------------------------------------

For testing, manually create or collect examples with known errors.
Otherwise, you won't know whether the model is genuinely detecting
problems or simply producing convincing explanations.

## 10. My recommended implementation strategy

I want to make one architectural decision clear before we start coding.

**Don't build a sophisticated AI agent. Build a multimodal analysis
pipeline.**

An agent introduces unnecessary complexity here. Your task is
predictable:

``` python
def analyze_production(
    character_reference,
    environment_reference,
    mastershot_reference,
    original_prompt,
    generated_image
):
    # 1. Understand production references
    requirements = extract_requirements(
        character_reference,
        environment_reference,
        mastershot_reference,
        original_prompt
    )

    # 2. Compare generated image
    findings = evaluate_output(
        requirements,
        generated_image
    )

    # 3. Generate corrections
    corrected_prompt = create_corrective_prompt(
        original_prompt,
        findings
    )

    # 4. Return structured report
    return {
        "requirements": requirements,
        "findings": findings,
        "corrected_prompt": corrected_prompt
    }
```

This is conceptual pseudocode. In the actual implementation, I would
initially make the extraction, evaluation and correction three clearly
defined stages within one service, with structured validation between
them.

## 11. What I want us to build first

**Start here**

**Milestone 1: Working frontend + API skeleton.**

No AI integration yet.

Our first deliverable should be:

-   React application running locally.
-   Five working inputs.
-   Image previews.
-   Original prompt input.
-   Analyze button.
-   FastAPI endpoint receiving all inputs.
-   Successful response confirming the received files.

Only after this works should we connect Gemini.

This isolates frontend/backend integration problems from AI problems.

Since you're already familiar with Python, React, Docker and Ollama, I
suggest keeping this local-first during development.

You can later deploy the frontend and backend independently.

**My proposed development order:**

`React UI → FastAPI → File handling → Gemini API → QA logic → JSON validation → QA dashboard → Testing`
