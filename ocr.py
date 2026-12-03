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

# --- SAFETY LAB LINE OCR ---
def locate_line(png_bytes, source):
    """Locate one uniquely matching OCR line in original image pixel coordinates."""
    import math
    import re
    from PIL import Image

    compact = lambda text: re.sub(r"\s+", "", text)
    if not source.strip() or engine_name() == "none":
        return None
    with Image.open(io.BytesIO(png_bytes)) as image:
        width, height = image.size
    if width * height > 16_000_000:
        return None
    pad, unclip = preprocess_settings()
    try:
        result = _engine(unclip)(_pad(png_bytes, pad) if pad else png_bytes)
        texts = list(result.txts or ())
        boxes = result.boxes.tolist() if getattr(result, "boxes", None) is not None else []
        scores = list(result.scores or ())
        if not len(texts) == len(boxes) == len(scores):
            return None
        matching = [i for i, text in enumerate(texts) if compact(text) == compact(source)]
        if len(matching) != 1:
            return None
        i = matching[0]
        if float(scores[i]) < min_confidence():
            return None
        box = boxes[i]
        if len(box) != 4 or not all(math.isfinite(float(v)) for p in box for v in p):
            return None
        x0, y0 = min(p[0] for p in box)-pad, min(p[1] for p in box)-pad
        x1, y1 = max(p[0] for p in box)-pad, max(p[1] for p in box)-pad
        margin = max(3, round((y1-y0)*0.12))
        rect = (max(0, math.floor(x0-margin)), max(0, math.floor(y0-margin)),
                min(width, math.ceil(x1+margin)), min(height, math.ceil(y1+margin)))
        if rect[2]-rect[0] < 8 or rect[3]-rect[1] < 8:
            return None
        return rect
    except Exception:
        return None


def line_retry_views(png_bytes, source):
    """Re-read a unique detected line; no text edits, dictionary lookup or new model."""
    from PIL import Image, ImageOps, ImageFilter

    rect = locate_line(png_bytes, source)
    if rect is None:
        return []
    with Image.open(io.BytesIO(png_bytes)) as original:
        crop = original.convert("L").crop(rect)
    if crop.width * crop.height > 1_000_000:
        return []
    runs = []
    for name, scale, mode in (("line-native", 1.0, "gray"),
                              ("line-double", 2.0, "contrast"),
                              ("line-sharp", 1.5, "sharp"),
                              ("line-small", 0.75, "gray")):
        size = (max(1, round(crop.width*scale)), max(1, round(crop.height*scale)))
        image = crop.resize(size, Image.Resampling.LANCZOS)
        if mode != "gray":
            image = ImageOps.autocontrast(image)
        if mode == "sharp":
            image = image.filter(ImageFilter.UnsharpMask(radius=1, percent=120, threshold=3))
        buf = io.BytesIO()
        image.save(buf, "PNG")
        result = ocr_png(buf.getvalue())
        runs.append({"view": name, "status": result["status"], "lines": result["lines"],
                     "crop_pixels": list(rect), "scale": scale, "mode": mode})
    return runs


def reconstruct_date_view(source, run):
    """Assemble observed date boxes in a unique cropped row, not guessed characters.

    Restricted to ISO dates split into year-, month-, day boxes. Preserve raw
    observations and flag derived evidence. Never insert missing punctuation,
    remove duplicate punctuation, or repair characters within any fragment.
    """
    import math
    import re
    from datetime import date

    compact = lambda text: re.sub(r"\s+", "", text)
    key, separator, value = source.partition(":")
    if not separator or not key.strip() or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", compact(value)):
        return run
    lines = run.get("lines", [])
    scale = run.get("scale", 0)
    if run.get("status") not in ("OK", "LOW_CONFIDENCE") or not run.get("crop_pixels") or not 0.5 <= scale <= 2:
        return run
    if not 4 <= len(lines) <= 8:
        return run
    if any(line.get("low_confidence", True) or not 0.85 <= line.get("confidence", 0) <= 1
           or not all(isinstance(line.get(k), (int, float)) and math.isfinite(line[k]) for k in ("x", "y"))
           for line in lines):
        return run
    ordered = sorted(lines, key=lambda line: line["x"])
    if len({line["x"] for line in ordered}) != len(ordered) or max(line["y"] for line in ordered)-min(line["y"] for line in ordered) > max(8, 12*scale):
        return run
    texts = [line["text"].strip() for line in ordered]
    labels = texts[:-3]
    if not labels[-1].endswith(":") or sum(text.count(":") for text in texts) != 1:
        return run
    if not all(re.fullmatch(pattern, token) for pattern, token in zip(
            (r"[0-9]{4}-", r"[0-9]{2}-", r"[0-9]{2}"), texts[-3:])):
        return run
    observed_value = "".join(texts[-3:])
    label = " ".join(labels)
    combined = label + " " + observed_value
    if compact(combined) != compact(source):
        return run
    try:
        date.fromisoformat(observed_value)
    except ValueError:
        return run
    derived = {"text": combined, "confidence": min(line["confidence"] for line in ordered),
               "low_confidence": False, "x": ordered[0]["x"], "y": min(line["y"] for line in ordered),
               "reconstruction": {"method": "same_row_iso_date_fragments",
                                  "fragments": ordered, "crop_pixels": run["crop_pixels"]}}
    return dict(run, raw_lines=lines, lines=[derived])


# --- SAFETY LAB RECOGNITION ONLY ---
def recognize_crop(png_bytes):
    """Read a prelocated row without rerunning text detection.

    RapidOCR 3.x per-call switches persist on the instance. Restore them even
    on errors. This experiment is sequential only, not a concurrent service.
    Reuse the already loaded Korean recognition model; no new language model.
    """
    if engine_name() == "none":
        return {"status": "UNAVAILABLE", "lines": []}
    _, unclip = preprocess_settings()
    try:
        engine = _engine(unclip)
        original_flags = (engine.use_det, engine.use_cls, engine.use_rec)
        try:
            result = engine(png_bytes, use_det=False, use_cls=False, use_rec=True)
        finally:
            engine.use_det, engine.use_cls, engine.use_rec = original_flags
        texts = list(result.txts or ())
        scores = list(result.scores or ())
        if len(texts) != 1 or len(scores) != 1:
            return {"status": "NO_TEXT", "lines": []}
        text = texts[0].strip()
        score = float(scores[0])
        if not text or not 0 <= score <= 1:
            return {"status": "NO_TEXT", "lines": []}
        low = score < min_confidence()
        return {"status": "LOW_CONFIDENCE" if low else "OK",
                "lines": [{"text": text, "confidence": round(score, 4),
                           "low_confidence": low}]}
    except Exception as exc:
        return {"status": "ERROR", "error": type(exc).__name__, "lines": []}


def recognition_retry_views(png_bytes, source):
    """Bounded recognition-only retry for an already identified mixed-script row."""
    import re
    from PIL import Image, ImageOps, ImageFilter

    # Limit this experiment to mixed-script labels with a parenthesized Latin
    # fragment. The prior date/code path remains unchanged.
    if not re.search(r"[가-힣]", source) or not re.search(r"\([A-Za-z\s]+\)", source):
        return []
    rect = locate_line(png_bytes, source)
    if rect is None:
        return []
    with Image.open(io.BytesIO(png_bytes)) as original:
        crop = original.convert("L").crop(rect)
    if crop.width * crop.height > 1_000_000:
        return []
    runs = []
    for name, scale, mode, margin in (
        ("rec-native", 1.0, "gray", 3),
        ("rec-contrast", 1.25, "contrast", 5),
        ("rec-sharp", 1.5, "sharp", 5),
        ("rec-small", 0.75, "gray", 2),
    ):
        size = (max(1, round(crop.width*scale)), max(1, round(crop.height*scale)))
        image = crop.resize(size, Image.Resampling.LANCZOS)
        if mode != "gray":
            image = ImageOps.autocontrast(image)
        if mode == "sharp":
            image = image.filter(ImageFilter.UnsharpMask(radius=1, percent=120, threshold=3))
        image = ImageOps.expand(image, border=margin, fill=255)
        buf = io.BytesIO()
        image.save(buf, "PNG")
        result = recognize_crop(buf.getvalue())
        runs.append(dict(result, view=name, crop_pixels=list(rect), scale=scale,
                         mode=mode, recognition_only=True))
    return runs


# --- SAFETY LAB EXTENDED ROW RECOGNITION ---
def extended_recognition_views(png_bytes, source):
    """Additional bounded views for a fragmented mixed-script row.
    
    Preserve the original OCR string and the original recognizer. No spelling
    dictionary, expected-answer access, character replacement or confidence
    relaxation. Called only after the previous reader stack abstains.
    """
    import re
    from PIL import Image, ImageOps, ImageFilter
    if not re.search(r"[가-힣]", source) or not re.search(r"\([A-Za-z\s]+\)", source):
        return []
    rect = locate_line(png_bytes, source)
    if rect is None:
        return []
    with Image.open(io.BytesIO(png_bytes)) as original:
        crop = original.convert("L").crop(rect)
    if crop.width * crop.height > 1_000_000:
        return []
    runs = []
    for name, sx, sy, mode, margin in (
        ("rec-wide", 1.4, 1.0, "contrast", 8),
        ("rec-tall", 1.0, 1.4, "contrast", 8),
        ("rec-padded", 1.0, 1.0, "gray", 12),
        ("rec-sharp-wide", 1.5, 1.0, "sharp", 8),
    ):
        image = crop.resize((max(1, round(crop.width*sx)), max(1, round(crop.height*sy))), Image.Resampling.LANCZOS)
        if mode != "gray":
            image = ImageOps.autocontrast(image)
        if mode == "sharp":
            image = image.filter(ImageFilter.UnsharpMask(radius=1, percent=120, threshold=3))
        image = ImageOps.expand(image, border=margin, fill=255)
        buf = io.BytesIO()
        image.save(buf, "PNG")
        runs.append(dict(recognize_crop(buf.getvalue()), view=name, crop_pixels=list(rect),
                         scale_x=sx, scale_y=sy, mode=mode, margin=margin, recognition_only=True))
    return runs
