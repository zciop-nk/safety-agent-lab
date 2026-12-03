import sys
import json
import re
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

import reader
from scripts.pdf_types_lab import run_questions, metrics

original_read = reader.read

def improved_read(question, hit):
    result = original_read(question, hit)

    if result is not None:
        return result

    if hit.get("content_type") != "chart_point":
        return None

    title = hit.get("content", "").split("|", 1)[0]

    if "safety incidents" not in title.casefold():
        return None

    translated = re.sub(
        r"(?<!\w)\uc548\uc804\uc0ac\uace0(?!\w)",
        "safety incidents",
        question
    )

    if translated == question:
        return None

    return original_read(translated, hit)


baseline = run_questions("advanced")

reader.read = improved_read

candidate = run_questions("advanced")

before = {r["question_id"]: r for r in baseline}
after = {r["question_id"]: r for r in candidate}

report = {
    "experiment": "IMPROVE-01",
    "baseline": metrics(baseline),
    "candidate": metrics(candidate),
    "improved_questions": [
        q for q in before
        if not before[q]["correct"] and after[q]["correct"]
    ],
    "regressions": [
        q for q in before
        if before[q]["correct"] and not after[q]["correct"]
    ],
    "remaining_failures": [
        r["question_id"] for r in candidate
        if not r["correct"]
    ]
}

path = Path("data/results/improve-01-reader.json")
path.write_text(
    json.dumps(report, ensure_ascii=False, indent=2),
    encoding="utf-8"
)

print(json.dumps(report, ensure_ascii=False, indent=2))
