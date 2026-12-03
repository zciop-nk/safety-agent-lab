"""Narrow, evidence-scoped bilingual chart reader; no provider calls."""
import re
from typing import Callable

VERSION = "reader-bilingual-v1"
ALIASES = (("안전사고", "safety incidents"),)


def build_reader(original_read: Callable) -> Callable:
    """Keep original reader and only retry a known chart-title alias.

    Do not relax the original content-word checks, OCR policy or citations.
    This is a deliberately limited DEV candidate, not a translation model.
    """
    def read(question, hit):
        result = original_read(question, hit)
        if result is not None:
            return result
        if hit.get("content_type") != "chart_point":
            return None
        title, separator, _ = hit.get("content", "").partition("|")
        if not separator:
            return None
        translated = question
        for source, target in ALIASES:
            if re.search(r"(?<!\w)" + re.escape(target) + r"(?!\w)", title, re.I):
                translated = re.sub(
                    r"(?<!\w)" + re.escape(source) + r"(?!\w)",
                    target, translated,
                )
        if translated == question:
            return None
        return original_read(translated, hit)
    return read
