"""Optional local visual-content classification (M2).

Primary path: zero-shot CLIP ViT-B/32 exported to int8 ONNX with a fixed,
versioned prompt set. Fallback: deterministic OpenCV measurements with
low-confidence heuristics. Content classification reports observable visual
characteristics only; application roles and character identities are out of
scope and never produced here.
"""

import importlib.metadata
import importlib.util
import threading
from pathlib import Path
from typing import Any

import numpy as np

from app.config import (
    CV_CLASSIFICATION_ENABLED,
    CV_CLASSIFICATION_MIN_CONFIDENCE,
    CV_CLASSIFICATION_MODEL_ID,
    CV_CLASSIFICATION_PROMPT_VERSION,
    CV_CLASSIFIER_DIR,
)

try:
    import cv2
except Exception:  # pragma: no cover - optional dependency
    cv2 = None

MODEL_ID = CV_CLASSIFICATION_MODEL_ID
VISION_FILE = "vision_model_quantized.onnx"
TEXT_FILE = "text_model_quantized.onnx"
TOKENIZER_FILE = "tokenizer.json"
MODEL_FILES = (VISION_FILE, TEXT_FILE, TOKENIZER_FILE)
SOURCE_REPO = "Xenova/clip-vit-base-patch32"
BASE_MODEL = "openai/clip-vit-base-patch32"
MODEL_LICENSE = "MIT"
INPUT_SIZE = 224
EMBED_DIM = 512
LOGIT_SCALE = 100.0
SEQUENCE_LENGTH = 77
DEFAULT_PAD_TOKEN = 49407
PROMPT_TEMPLATES = ("{}", "a photo of {}", "a picture of {}")

# Ordered groups keep the evidence stable across runs. Each group is scored
# independently so multiple attributes can be selected for one image.
PROMPTS: dict[str, dict[str, tuple[str, ...]]] = {
    "setting": {
        "indoor_scene": ("an indoor scene", "an interior room inside a building"),
        "outdoor_scene": ("an outdoor scene", "an exterior view outside"),
    },
    "architecture": {
        "architecture": ("a building or architecture", "a monument or landmark"),
        "no_architecture": (
            "a natural landscape",
            "an indoor room",
            "a person",
            "a document page",
            "outdoor scenery in nature",
        ),
    },
    "landscape": {
        "landscape": (
            "a natural landscape",
            "mountains and lakes",
            "outdoor scenery in nature",
        ),
        "no_landscape": (
            "a building or architecture",
            "a document page",
            "an indoor room",
            "a portrait of a person",
        ),
    },
    "style": {
        "photograph": (
            "a photograph",
            "a real camera photo",
            "a realistic photo of a person or scene",
        ),
        "illustration": (
            "an illustration or drawing",
            "a painting or artwork",
            "a cartoon",
        ),
    },
    "time_of_day": {
        "daytime": ("a daytime scene", "a scene in daylight"),
        "nighttime": ("a nighttime scene", "a scene at night with lights"),
    },
    "people": {
        "person_present": (
            "a photo of a person or people",
            "people visible in the scene",
            "a portrait",
        ),
        "person_absent": (
            "an empty scene",
            "a scene with nobody in it",
            "scenery with no people",
        ),
    },
    "document": {
        "document": ("a document page with text", "a printed paper page"),
        "not_document": (
            "a photograph of a scene",
            "an illustration or artwork",
            "a building or landscape",
        ),
    },
}
GROUP_ORDER = tuple(PROMPTS)

_LOCK = threading.Lock()
_STATE: dict[str, Any] = {
    "tokenizer": None,
    "vision": None,
    "text": None,
    "prompt_embeds": None,
    "verified": False,
    "error": None,
}

_MEAN = np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32)
_STD = np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32)


def _installed(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _package_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except Exception:
        return None


def model_dir() -> Path:
    return Path(CV_CLASSIFIER_DIR)


def missing_artifacts(directory: Path | None = None) -> list[str]:
    base = Path(directory) if directory is not None else model_dir()
    return [name for name in MODEL_FILES if not (base / name).is_file()]


def dependencies_available() -> bool:
    return _installed("onnxruntime") and _installed("tokenizers")


def model_files_present() -> bool:
    return not missing_artifacts()


def loaded() -> bool:
    return _STATE["vision"] is not None and _STATE["text"] is not None


def verified() -> bool:
    return bool(_STATE["verified"])


def load_error() -> str | None:
    return _STATE["error"]


def reset() -> None:
    """Drop loaded sessions (used by tests)."""
    with _LOCK:
        _STATE.update(
            {
                "tokenizer": None,
                "vision": None,
                "text": None,
                "prompt_embeds": None,
                "verified": False,
                "error": None,
            }
        )


# ------------------------------------------------------------------ model


def _encode_text(tokenizer, session, texts: list[str]) -> np.ndarray:
    pad_id = tokenizer.token_to_id("<|endoftext|>") or DEFAULT_PAD_TOKEN
    ids = np.full((len(texts), SEQUENCE_LENGTH), pad_id, dtype=np.int64)
    for row, text in enumerate(texts):
        encoded = tokenizer.encode(text).ids[:SEQUENCE_LENGTH]
        ids[row, : len(encoded)] = encoded
    output = session.run(None, {"input_ids": ids})[0]
    return output / np.linalg.norm(output, axis=1, keepdims=True)


def _prompt_embeddings(tokenizer, session) -> dict[tuple[str, str], np.ndarray]:
    texts: list[str] = []
    keys: list[tuple[str, str]] = []
    for group in GROUP_ORDER:
        for label, phrases in PROMPTS[group].items():
            keys.append((group, label))
            texts.extend(template.format(phrase) for phrase in phrases for template in PROMPT_TEMPLATES)
    encoded = _encode_text(tokenizer, session, texts)
    cursor = 0
    embeddings: dict[tuple[str, str], np.ndarray] = {}
    for group in GROUP_ORDER:
        for label, phrases in PROMPTS[group].items():
            count = len(phrases) * len(PROMPT_TEMPLATES)
            mean = encoded[cursor : cursor + count].mean(axis=0)
            cursor += count
            embeddings[(group, label)] = mean / np.linalg.norm(mean)
    return embeddings


def _load() -> dict[str, Any]:
    if _STATE["vision"] is not None:
        return _STATE
    with _LOCK:
        if _STATE["vision"] is not None:
            return _STATE
        try:
            import onnxruntime as ort
            from tokenizers import Tokenizer

            base = model_dir()
            missing = missing_artifacts(base)
            if missing:
                raise FileNotFoundError(
                    f"missing classifier artifact(s) in {base}: {', '.join(missing)}"
                )
            tokenizer = Tokenizer.from_file(str(base / TOKENIZER_FILE))
            vision = ort.InferenceSession(
                str(base / VISION_FILE), providers=["CPUExecutionProvider"]
            )
            text = ort.InferenceSession(
                str(base / TEXT_FILE), providers=["CPUExecutionProvider"]
            )
            prompt_embeds = _prompt_embeddings(tokenizer, text)
            _STATE.update(
                {
                    "tokenizer": tokenizer,
                    "vision": vision,
                    "text": text,
                    "prompt_embeds": prompt_embeds,
                    "verified": False,
                    "error": None,
                }
            )
        except Exception as exc:
            _STATE["error"] = f"{exc.__class__.__name__}: {str(exc)[:240]}"
            raise
    return _STATE


def _image_embedding(state: dict[str, Any], image: "np.ndarray") -> np.ndarray:
    rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    height, width = rgb.shape[:2]
    scale = INPUT_SIZE / min(height, width)
    resized_h = max(INPUT_SIZE, int(round(height * scale)))
    resized_w = max(INPUT_SIZE, int(round(width * scale)))
    resized = cv2.resize(rgb, (resized_w, resized_h), interpolation=cv2.INTER_CUBIC)
    top = (resized_h - INPUT_SIZE) // 2
    left = (resized_w - INPUT_SIZE) // 2
    crop = resized[top : top + INPUT_SIZE, left : left + INPUT_SIZE].astype(np.float32) / 255.0
    tensor = ((crop - _MEAN) / _STD).transpose(2, 0, 1)[None, ...]
    output = state["vision"].run(None, {"pixel_values": tensor})[0]
    vector = output[0]
    return vector / np.linalg.norm(vector)


def _softmax(values: np.ndarray) -> np.ndarray:
    shifted = values - values.max()
    exponent = np.exp(shifted)
    return exponent / exponent.sum()


def _model_provenance() -> dict[str, Any]:
    return {
        "id": MODEL_ID,
        "name": "CLIP ViT-B/32",
        "framework": "onnxruntime",
        "framework_version": _package_version("onnxruntime"),
        "quantization": "int8_dynamic",
        "embedding_dim": EMBED_DIM,
        "input_size": INPUT_SIZE,
        "source": SOURCE_REPO,
        "base_model": BASE_MODEL,
        "license": MODEL_LICENSE,
        "prompt_version": CV_CLASSIFICATION_PROMPT_VERSION,
        "logit_scale": LOGIT_SCALE,
    }


def _model_result(image: "np.ndarray") -> dict[str, Any]:
    state = _load()
    embedding = _image_embedding(state, image)
    min_confidence = CV_CLASSIFICATION_MIN_CONFIDENCE
    prompt_embeds = state["prompt_embeds"]

    groups: dict[str, Any] = {}
    labels: list[dict[str, Any]] = []
    for group in GROUP_ORDER:
        names = list(PROMPTS[group])
        scores = np.array(
            [float(np.dot(embedding, prompt_embeds[(group, name)])) * LOGIT_SCALE for name in names]
        )
        probs = _softmax(scores)
        order = np.argsort(probs)[::-1]
        top_index = int(order[0])
        top_label = names[top_index]
        top_confidence = float(probs[top_index])
        uncertain = top_confidence < min_confidence
        groups[group] = {
            "status": "ok",
            "label": top_label,
            "confidence": round(top_confidence, 3),
            "uncertain": uncertain,
            "scores": [
                {"label": names[int(index)], "confidence": round(float(probs[int(index)]), 3)}
                for index in order
            ],
        }
        labels.append(
            {
                "label": top_label,
                "group": group,
                "confidence": round(top_confidence, 3),
                "uncertain": uncertain,
            }
        )

    _STATE["verified"] = True
    return {
        "status": "ok",
        "method": "zero_shot_clip",
        "model": _model_provenance(),
        "device": "cpu",
        "thresholds": {
            "min_confidence": min_confidence,
            "logit_scale": LOGIT_SCALE,
            "prompt_version": CV_CLASSIFICATION_PROMPT_VERSION,
        },
        "groups": groups,
        "labels": labels,
        "confident_labels": [item["label"] for item in labels if not item["uncertain"]],
        "uncertain_labels": [item["label"] for item in labels if item["uncertain"]],
        "note": (
            "Zero-shot content labels describe observable visual characteristics; "
            "they never identify characters or infer production roles."
        ),
    }


# -------------------------------------------------------------- heuristics


def _heuristic_label(scores: dict[str, float], min_confidence: float, force_uncertain: bool = False) -> dict[str, Any]:
    names = list(scores)
    values = np.array([scores[name] for name in names], dtype=np.float32)
    probs = _softmax(values)
    order = np.argsort(probs)[::-1]
    top_index = int(order[0])
    top_label = names[top_index]
    confidence = float(probs[top_index])
    uncertain = force_uncertain or confidence < min_confidence
    return {
        "status": "ok",
        "label": top_label,
        "confidence": round(confidence, 3),
        "uncertain": uncertain,
        "scores": [
            {"label": names[int(index)], "confidence": round(float(probs[int(index)]), 3)}
            for index in order
        ],
    }


def _heuristics_result(image: "np.ndarray") -> dict[str, Any]:
    min_confidence = CV_CLASSIFICATION_MIN_CONFIDENCE
    if cv2 is None:
        return {
            "status": "unavailable",
            "method": "none",
            "model": None,
            "groups": {},
            "labels": [],
            "confident_labels": [],
            "uncertain_labels": [],
            "note": "Neither the classification model nor OpenCV is available.",
        }

    small = cv2.resize(image, (96, 96), interpolation=cv2.INTER_AREA)
    rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB).astype(np.float32)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV).astype(np.float32)
    luminance = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
    mean_luminance = float(luminance.mean())
    saturation_mean = float(hsv[:, :, 1].mean() / 255.0)
    red_green = rgb[:, :, 0] - rgb[:, :, 1]
    yellow_blue = 0.5 * (rgb[:, :, 0] + rgb[:, :, 1]) - rgb[:, :, 2]
    colorfulness = float(
        np.sqrt(red_green.std() ** 2 + yellow_blue.std() ** 2)
        + 0.3 * np.sqrt(red_green.mean() ** 2 + yellow_blue.mean() ** 2)
    )
    edge_density = float(cv2.Canny(gray.astype(np.uint8), 80, 160).mean() / 255.0)

    day_night = _heuristic_label({"nighttime": 0.0, "daytime": 0.0}, min_confidence)
    # Deterministic hints stay uncertain by construction: luminance alone
    # cannot separate a dark interior from a night exterior.
    if mean_luminance <= 70:
        day_night = _heuristic_label({"nighttime": 1.0, "daytime": 0.0}, min_confidence, force_uncertain=True)
    else:
        day_night = _heuristic_label({"daytime": 1.0, "nighttime": 0.0}, min_confidence, force_uncertain=True)

    groups: dict[str, Any] = {}
    for group in GROUP_ORDER:
        if group == "time_of_day":
            groups[group] = day_night
        elif group == "style":
            illustration_score = max(0.0, (saturation_mean - 0.35) * 2.0) + max(
                0.0, (colorfulness - 55.0) / 80.0
            )
            photograph_score = max(0.0, (0.35 - saturation_mean) * 1.5) + max(
                0.0, (edge_density - 0.08) * 4.0
            )
            groups[group] = _heuristic_label(
                {"illustration": illustration_score, "photograph": photograph_score},
                min_confidence,
                force_uncertain=True,
            )
        else:
            groups[group] = {
                "status": "unknown",
                "label": None,
                "confidence": None,
                "uncertain": True,
                "scores": [],
            }

    labels = [
        {
            "label": groups[group]["label"],
            "group": group,
            "confidence": groups[group]["confidence"],
            "uncertain": groups[group]["uncertain"],
        }
        for group in GROUP_ORDER
        if groups[group]["label"] is not None
    ]
    return {
        "status": "partial",
        "method": "opencv_heuristics",
        "model": {
            "id": "opencv-heuristics",
            "name": "OpenCV deterministic measurements",
            "framework": "opencv",
            "framework_version": getattr(cv2, "__version__", None),
            "license": "Apache-2.0",
            "prompt_version": None,
        },
        "device": "cpu",
        "thresholds": {
            "min_confidence": min_confidence,
            "note": "Heuristic labels are always marked uncertain.",
        },
        "measurements": {
            "mean_luminance": round(mean_luminance, 2),
            "saturation_mean": round(saturation_mean, 3),
            "colorfulness": round(colorfulness, 2),
            "edge_density": round(edge_density, 4),
        },
        "groups": groups,
        "labels": labels,
        "confident_labels": [],
        "uncertain_labels": [item["label"] for item in labels],
        "note": (
            "Classification model unavailable; only deterministic measurements and "
            "low-confidence heuristics were produced. Scene, object and document "
            "labels stay unknown. They never identify characters or infer production roles."
        ),
    }


# ----------------------------------------------------------------- public


def _person_block(result: dict[str, Any], detection: dict[str, Any] | None) -> dict[str, Any]:
    people = (result.get("groups") or {}).get("people") or {}
    confidence = people.get("confidence")
    presence_source = None
    if people.get("status") != "ok" or people.get("label") is None:
        presence = "unknown"
        confidence = None
    elif people.get("uncertain"):
        presence = "uncertain"
    elif people.get("label") == "person_present":
        presence = "present"
        presence_source = "model"
    else:
        presence = "absent"
        presence_source = "model"

    detection = detection if isinstance(detection, dict) else {}
    counts = detection.get("counts") if detection.get("status") == "ok" else None
    count = None
    if isinstance(counts, dict) and isinstance(counts.get("person"), int):
        count = counts["person"]
    if count is not None and presence in {"unknown", "uncertain"}:
        presence = "present" if count > 0 else "absent"
        presence_source = "yolo_count"

    return {
        "presence": presence,
        "confidence": confidence,
        "presence_source": presence_source,
        "count": count,
        "count_status": "ok" if count is not None else detection.get("status", "unavailable"),
        "count_source": "yolo" if count is not None else None,
    }


def classify(image: "np.ndarray", *, detection: dict[str, Any] | None = None) -> dict[str, Any]:
    if image is None or not isinstance(image, np.ndarray):
        return {
            "status": "unavailable",
            "error": "No decoded image was provided.",
            "labels": [],
            "confident_labels": [],
            "uncertain_labels": [],
        }
    if not CV_CLASSIFICATION_ENABLED:
        return {
            "status": "disabled",
            "note": "Content classification is disabled by configuration.",
            "labels": [],
            "confident_labels": [],
            "uncertain_labels": [],
        }

    model_error = None
    try:
        result = _model_result(image)
    except Exception as exc:
        model_error = f"{exc.__class__.__name__}: {str(exc)[:240]}"
        result = _heuristics_result(image)
        if result.get("status") == "partial":
            result["model_error"] = model_error
            result["note"] = (
                "Classification model unavailable or failed; " + result["note"]
            )

    result["person"] = _person_block(result, detection)
    return result
