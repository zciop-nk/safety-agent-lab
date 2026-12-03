"""Measured run comparison, independent from RAG engine."""
import re
from collections import Counter

CONDITIONS = ("dataset_sha256", "corpus_sha256", "grader_sha256", "environment_id", "mode")
STATES = ("improved", "regressed", "stable_pass", "stable_fail", "missing")

def validate(run):
    if not isinstance(run, dict) or not isinstance(run.get("run_id"), str) or not run["run_id"]:
        raise ValueError("run_id required")
    if not re.fullmatch(r"[0-9a-f]{40}", str(run.get("commit_sha", ""))):
        raise ValueError("commit_sha required")
    if run.get("status") not in ("success", "failed"):
        raise ValueError("status required")
    if not isinstance(run.get("conditions"), dict) or not isinstance(run.get("items"), list):
        raise ValueError("conditions/items required")
    seen = set()
    for item in run["items"]:
        if not isinstance(item, dict) or not isinstance(item.get("item_id"), str) or not item["item_id"] or item["item_id"] in seen:
            raise ValueError("invalid or duplicate item_id")
        if item.get("outcome") not in ("pass", "fail", None):
            raise ValueError("invalid outcome")
        seen.add(item["item_id"])
    return run

def compare(a, b):
    validate(a); validate(b)
    mismatch = [key for key in CONDITIONS
                if not a["conditions"].get(key) or a["conditions"].get(key) != b["conditions"].get(key)]
    if a["status"] != "success" or b["status"] != "success":
        mismatch.append("status")
    if mismatch:
        return {"comparable": False, "mismatch": mismatch, "counts": None, "items": []}
    left = {x["item_id"]: x for x in a["items"]}
    right = {x["item_id"]: x for x in b["items"]}
    rows = []
    counts = Counter({s: 0 for s in STATES})
    for key in sorted(left.keys() | right.keys()):
        x, y = left.get(key), right.get(key)
        p, q = (x or {}).get("outcome"), (y or {}).get("outcome")
        state = ("missing" if p is None or q is None else
                 "improved" if p == "fail" and q == "pass" else
                 "regressed" if p == "pass" and q == "fail" else
                 "stable_pass" if p == "pass" else "stable_fail")
        counts[state] += 1
        rows.append({"item_id": key, "group": (y or x).get("group", "미분류"), "state": state, "a": x, "b": y})
    return {"comparable": True, "mismatch": [], "counts": dict(counts), "items": rows}
