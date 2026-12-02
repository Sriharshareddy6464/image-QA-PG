from app.services.batches import BatchStore
from app.services.prompt_engine import interpreter, prompt_builder, scene_context

STATUS_ORDER = {"PASS": 0, "WARNING": 1, "NEEDS_REVIEW": 2, "BLOCKED": 3}


def validate_output(output: str) -> list[str]:
    problems: list[str] = []
    cursor = 0
    for heading in prompt_builder.SECTION_HEADINGS:
        index = output.find(heading, cursor)
        if index < 0:
            problems.append(f"Missing section: {heading}")
            continue
        cursor = index + len(heading)
        body_start = cursor
        next_heading = min(
            (
                output.find(other, body_start)
                for other in prompt_builder.SECTION_HEADINGS
                if output.find(other, body_start) >= 0
            ),
            default=len(output),
        )
        if not output[body_start:next_heading].strip():
            problems.append(f"Empty section: {heading}")
    return problems


def combine_status(*statuses: str | None) -> str:
    best = "PASS"
    for status in statuses:
        if status and STATUS_ORDER.get(status, 0) > STATUS_ORDER.get(best, 0):
            best = status
    return best


def generate_prompt(store: BatchStore, batch_id: str, scene_ref: str) -> dict | None:
    context = scene_context.build_context(store, batch_id, scene_ref)
    if context is None:
        return None
    built = prompt_builder.build(context)
    problems = validate_output(built["output"])
    status = combine_status(context.status, "NEEDS_REVIEW" if problems else None)
    built["meta"]["validation_errors"] = problems
    built["meta"]["status"] = status
    built["meta"]["scene_id"] = context.scene.id
    return {"status": status, "output": built["output"], "meta": built["meta"]}


def interpret(message: str) -> interpreter.BatchIntent:
    return interpreter.interpret(message)
