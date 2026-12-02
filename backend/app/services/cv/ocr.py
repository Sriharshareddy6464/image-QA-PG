import numpy as np

from app.config import OCR_MIN_CONFIDENCE


def extract(image: "np.ndarray") -> dict:
    engine_error = None
    try:
        return _tesseract(image)
    except Exception as exc:
        engine_error = f"tesseract: {exc.__class__.__name__}"
    try:
        return _paddle(image)
    except Exception as exc:
        engine_error = (engine_error or "") + f"; paddleocr: {exc.__class__.__name__}"
    return {
        "status": "unavailable",
        "error": engine_error or "No OCR engine is installed.",
        "lines": [],
        "text": "",
        "note": "OCR is optional; native PDF/DOCX/XLSX text parsing is unaffected.",
    }


def _tesseract(image: "np.ndarray") -> dict:
    import pytesseract
    from pytesseract import Output

    data = pytesseract.image_to_data(
        image, output_type=Output.DICT, config="--psm 6"
    )
    lines = []
    words: list[str] = []
    for index, text in enumerate(data.get("text", [])):
        cleaned = (text or "").strip()
        if not cleaned:
            continue
        try:
            confidence = float(data["conf"][index])
        except (ValueError, TypeError):
            confidence = -1.0
        if confidence < OCR_MIN_CONFIDENCE * 100:
            continue
        words.append(cleaned)
        lines.append(
            {
                "text": cleaned,
                "confidence": round(confidence / 100.0, 3),
                "bbox": {
                    "x": int(data["left"][index]),
                    "y": int(data["top"][index]),
                    "width": int(data["width"][index]),
                    "height": int(data["height"][index]),
                },
            }
        )
    return {
        "status": "ok",
        "engine": "tesseract",
        "lines": lines[:200],
        "text": " ".join(words)[:4000],
    }


def _paddle(image: "np.ndarray") -> dict:
    from paddleocr import PaddleOCR

    engine = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
    result = engine.ocr(image, cls=True) or []
    lines = []
    for page in result:
        for item in page or []:
            points, (text, confidence) = item
            if float(confidence) < OCR_MIN_CONFIDENCE:
                continue
            xs = [point[0] for point in points]
            ys = [point[1] for point in points]
            lines.append(
                {
                    "text": str(text),
                    "confidence": round(float(confidence), 3),
                    "bbox": {
                        "x": int(min(xs)),
                        "y": int(min(ys)),
                        "width": int(max(xs) - min(xs)),
                        "height": int(max(ys) - min(ys)),
                    },
                }
            )
    return {
        "status": "ok",
        "engine": "paddleocr",
        "lines": lines[:200],
        "text": " ".join(line["text"] for line in lines)[:4000],
    }
