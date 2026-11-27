from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.config import MAX_PROMPT_CHARS, MIN_PROMPT_CHARS
from app.schemas.qa_schema import QAReport
from app.services import vision
from app.services.uploads import validate_image

router = APIRouter(prefix="/api/qa", tags=["qa"])

IMAGE_FIELDS = (
    "character_reference",
    "environment_reference",
    "mastershot_reference",
    "generated_image",
)


@router.post("/analyze", response_model=QAReport)
async def analyze(
    character_reference: UploadFile = File(...),
    environment_reference: UploadFile = File(...),
    mastershot_reference: UploadFile = File(...),
    original_prompt: str = Form(...),
    generated_image: UploadFile = File(...),
) -> QAReport:
    prompt = original_prompt.strip()
    if len(prompt) < MIN_PROMPT_CHARS:
        raise HTTPException(
            status_code=400,
            detail=f"original_prompt: must be at least {MIN_PROMPT_CHARS} characters.",
        )
    if len(prompt) > MAX_PROMPT_CHARS:
        raise HTTPException(
            status_code=400,
            detail=f"original_prompt: must be at most {MAX_PROMPT_CHARS} characters.",
        )

    uploads = {
        "character_reference": character_reference,
        "environment_reference": environment_reference,
        "mastershot_reference": mastershot_reference,
        "generated_image": generated_image,
    }
    images = {field: await validate_image(field, uploads[field]) for field in IMAGE_FIELDS}

    try:
        return await vision.analyze_production(images, prompt)
    except vision.VisionNotConfiguredError:
        raise HTTPException(
            status_code=503,
            detail=(
                "The QA engine is not configured. Set GEMINI_API_KEY in backend/.env "
                "and restart the server."
            ),
        )
    except vision.VisionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))
