"""DEV candidate: verify Latin suffix spacing using original row pixels.

This is deliberately limited to separated glyphs in horizontal, mixed-script
labels. It is not a general English word segmenter. No dictionaries or
evaluation answers are used. Derived text is never represented as raw OCR.
"""
import io
import re
from statistics import median

import ocr


def glyph_geometry(crop, letters):
    """Reject ambiguous glyph counts and large gaps in the parenthetical suffix."""
    import numpy as np
    from PIL import Image

    if not 6 <= letters <= 24 or crop.width * crop.height > 1_000_000:
        return None
    arr = np.asarray(crop.convert("L"))
    checks = []
    for threshold in (90, 140):
        ink = arr < threshold
        ys, xs = np.where(ink)
        if not len(xs):
            return None
        height = int(ys.max() - ys.min() + 1)
        if height < 12 or height > crop.height * 0.95:
            return None
        runs = []
        start = None
        for x, present in enumerate([*ink.any(axis=0), False]):
            if present and start is None:
                start = x
            elif not present and start is not None:
                runs.append((start, x))
                start = None
        # OCR independently supplies the parenthesized suffix. Require one
        # distinct column run per Latin glyph and each parenthesis.
        if len(runs) < letters + 3:
            return None
        suffix = runs[-(letters+2):]
        body = suffix[1:-1]
        widths = [b-a for a,b in body]
        gaps = [body[i+1][0]-body[i][1] for i in range(len(body)-1)]
        typical = median(gaps)
        if typical < 2 or min(widths) < 2 or max(widths) > height:
            return None
        # Conservative uniform-spacing gate; a word-sized gap is not erased.
        if max(gaps) > 1.6 * typical or max(gaps) > 0.95 * height:
            return None
        for a,b in (suffix[0], suffix[-1]):
            yy,_ = np.where(ink[:,a:b])
            if not len(yy) or b-a > height*0.45 or int(yy.max()-yy.min()+1) < height*0.55:
                return None
        checks.append({"threshold": threshold, "row_ink_height": height,
                       "suffix_runs": suffix, "letter_gaps": gaps,
                       "median_gap": typical, "max_gap": max(gaps)})
    if any(abs(a-b) > 3 for pair1,pair2 in zip(checks[0]["suffix_runs"],checks[1]["suffix_runs"])
           for a,b in zip(pair1,pair2)):
        return None
    return checks


def reconstruct_views(png_bytes, source, observations):
    """Return explicitly derived votes only after character and pixel checks."""
    from PIL import Image
    parsed = re.fullmatch(r"([^:\n]{1,60}:\s*[^()\n]+?)\s*\(([A-Za-z\s]+)\)", source)
    if not parsed or not re.search(r"[가-힣]", parsed[1]):
        return []
    prefix = parsed[1].rstrip()
    compact = lambda s: re.sub(r"\s+", "", s)
    word = compact(parsed[2])
    if not 6 <= len(word) <= 24 or not re.search(r"[A-Za-z]\s+[A-Za-z]", parsed[2]):
        return []
    accepted = []
    seen = set()
    for run in observations:
        name = run.get("view")
        if not isinstance(name, str) or not name or name in seen:
            return []
        seen.add(name)
        if run.get("recognition_only") is not True or run.get("status") != "OK":
            continue
        lines = run.get("lines", [])
        if len(lines) != 1:
            continue
        row = lines[0]
        if row.get("low_confidence", True) or not 0.85 <= row.get("confidence", 0) <= 1:
            continue
        match = re.fullmatch(r"([^:\n]{1,60}:\s*[^()\n]+?)\s*\(([A-Za-z\s]+)\)", row["text"])
        if not match or match[1].rstrip() != prefix or compact(match[2]) != word:
            return []
        accepted.append((run,row,match[2]))
    if len(accepted) < 3 or len({part for _,_,part in accepted}) < 2:
        return []
    rect = ocr.locate_line(png_bytes, source)
    if rect is None or any(run.get("crop_pixels") != list(rect) for run,_,_ in accepted):
        return []
    with Image.open(io.BytesIO(png_bytes)) as image:
        if image.width * image.height > 16_000_000:
            return []
        geometry = glyph_geometry(image.crop(rect), len(word))
    if geometry is None:
        return []
    # All derived votes refer to the SAME geometry: not independent models.
    # Raw text remains in reconstruction metadata and original report views.
    result = []
    for run,row,_ in accepted:
        reconstruction = {"method":"latin_glyph_spacing", "raw_line":row["text"],
                          "crop_pixels":list(rect), "geometry":geometry,
                          "derived":True, "shared_geometry":True}
        result.append(dict(run, raw_lines=run["lines"],
                           lines=[dict(row,text=prefix+" ("+word+")",reconstruction=reconstruction)]))
    return result
