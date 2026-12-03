"""Optional local OCR for scanned pages and embedded images (no external API).

Engine selection (LAB_OCR): ``auto`` (default) uses RapidOCR when it is installed
(``pip install -r requirements-ocr.txt``), ``rapidocr`` requires it, ``off`` disables OCR.
Without an engine every OCR request returns the explicit status ``UNAVAILABLE`` so a
scanned page is never stored as if it were an empty or fully parsed page.

The Korean recognition model (PP-OCRv5 mobile) also reads Latin letters and digits, so one
model covers Korean, English and mixed lines. It is downloaded once from the RapidOCR model
hub on first use; document text is never sent anywhere.
"""
import io
import logging
import os

OCR_DPI = 300  # Measured: Korean lines at 200 DPI/14pt were misread, 300 DPI read correctly.
_ENGINES = {}


def preprocess_settings():
    """LAB_OCR_PAD: white border (pixels) added around the grayscale image, default 40.
    LAB_OCR_UNCLIP: text-box expansion ratio of the detector, default 1.8 (RapidOCR: 1.6).
    Both only change how the image is presented to the detector; recognised text is never
    rewritten. Measured on this lab's synthetic fixtures (Korean scan page CER 0.20 -> 0.05,
    image labels 0.50 -> 0.32, 60-DPI page 0.46 -> 0.50), i.e. tuned on the same data it is
    evaluated on. LAB_OCR_PAD=0 and LAB_OCR_UNCLIP=1.6 restore the engine defaults.
    """
    pad = int(os.getenv("LAB_OCR_PAD", "40"))
    unclip = os.getenv("LAB_OCR_UNCLIP", "1.8").strip()
    if not 0 <= pad <= 200:
        raise ValueError("LAB_OCR_PAD must be between 0 and 200.")
    unclip = float(unclip) if unclip else None
    if unclip is not None and not 1.0 <= unclip <= 3.0:
        raise ValueError("LAB_OCR_UNCLIP must be between 1.0 and 3.0.")
    return pad, unclip


def settings_tag():
    """Short label for the processing version, e.g. '' (defaults) or 'pad40-unclip1.8'."""
    pad, unclip = preprocess_settings()
    if (pad, unclip) == (0, 1.6):
        return ""  # engine defaults (behaviour before 2026-12-03)
    return f"pad{pad}-unclip{unclip:g}"


def min_confidence():
    value = float(os.getenv("LAB_OCR_MIN_CONFIDENCE", "0.80"))
    if not 0 <= value <= 1:
        raise ValueError("LAB_OCR_MIN_CONFIDENCE must be between 0 and 1.")
    return value


def engine_name():
    """Return 'rapidocr' or 'none' without loading any model."""
    choice = os.getenv("LAB_OCR", "auto").strip().lower()
    if choice not in ("auto", "rapidocr", "off"):
        raise ValueError("LAB_OCR must be auto, rapidocr or off.")
    if choice == "off":
        return "none"
    try:
        import rapidocr  # noqa: F401
    except ImportError:
        if choice == "rapidocr":
            raise ValueError("LAB_OCR=rapidocr but the rapidocr package is not installed.") from None
        return "none"
    return "rapidocr"


def _engine(unclip=None):
    if unclip not in _ENGINES:
        from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR

        logging.getLogger("RapidOCR").setLevel(logging.WARNING)
        params = {
            "Global.log_level": "warning",
            "Rec.lang_type": LangRec.KOREAN,
            "Rec.ocr_version": OCRVersion.PPOCRV5,
            "Rec.model_type": ModelType.MOBILE,
        }
        if unclip is not None:
            params["Det.unclip_ratio"] = unclip
        _ENGINES[unclip] = RapidOCR(params=params)
    return _ENGINES[unclip]


def _pad(png_bytes, pad):
    from PIL import Image, ImageOps

    image = Image.open(io.BytesIO(png_bytes)).convert("L")
    image = ImageOps.expand(image, border=pad, fill=255)
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def ocr_png(png_bytes):
    """OCR one PNG image. Returns a JSON-serialisable dict with an explicit status."""
    name = engine_name()
    if name == "none":
        return {"status": "UNAVAILABLE", "engine": "none", "lines": [], "mean_confidence": None}
    pad, unclip = preprocess_settings()
    try:
        result = _engine(unclip)(_pad(png_bytes, pad) if pad else png_bytes)
    except Exception as exc:  # A broken model must not look like an empty page.
        return {"status": "ERROR", "engine": name, "error": type(exc).__name__, "lines": [], "mean_confidence": None}
    texts = list(result.txts or ())
    scores = [float(score) for score in (result.scores or ())]
    boxes = result.boxes.tolist() if getattr(result, "boxes", None) is not None else [None] * len(texts)
    threshold = min_confidence()
    lines = []
    for text, score, box in zip(texts, scores, boxes):
        top = min(point[1] for point in box) if box else 0.0
        left = min(point[0] for point in box) if box else 0.0
        lines.append({"text": text.strip(), "confidence": round(score, 4), "low_confidence": score < threshold,
                      "y": round(top, 1), "x": round(left, 1)})
    lines = [line for line in lines if line["text"]]
    lines.sort(key=lambda line: (round(line["y"] / 12), line["x"]))  # reading order: rows, then left→right
    if not lines:
        return {"status": "NO_TEXT", "engine": name, "lines": [], "mean_confidence": None}
    mean = round(sum(line["confidence"] for line in lines) / len(lines), 4)
    status = "LOW_CONFIDENCE" if any(line["low_confidence"] for line in lines) else "OK"
    return {"status": status, "engine": name, "lines": lines, "mean_confidence": mean}

# --- SAFETY LAB IMPROVE 02 ---
def retry_views(png_bytes):
    """Bounded local re-OCR on different image presentations; never rewrite recognised text."""
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(png_bytes)) as original:
        if original.width * original.height > 16_000_000:
            return []
        gray = original.convert("L")
    runs = []
    for name, scale, contrast in (("gray-small", 0.8, False),
                                  ("contrast-original", 1.0, True),
                                  ("contrast-large", 1.25, True)):
        size = (max(1, round(gray.width * scale)), max(1, round(gray.height * scale)))
        if size[0] * size[1] > 16_000_000:
            continue
        image = gray.resize(size, Image.Resampling.LANCZOS)
        if contrast:
            image = ImageOps.autocontrast(image)
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        result = ocr_png(buffer.getvalue())
        runs.append({"view": name, "status": result["status"], "lines": result["lines"]})
    return runs
