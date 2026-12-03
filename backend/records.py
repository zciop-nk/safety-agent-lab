"""Measured run comparison, independent from RAG engine."""
import re
import math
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
        if mismatch:
            state = None
        else:
            counts[state] += 1
        rows.append({"item_id": key, "group": (y or x).get("group", "미분류"), "state": state, "a": x, "b": y})
    metrics = []
    am, bm = a.get("metrics") or {}, b.get("metrics") or {}
    for key in sorted(am.keys() | bm.keys()):
        x, y = am.get(key), bm.get(key)
        delta = None
        if isinstance(x, dict) and isinstance(y, dict):
            p, q = x.get("value"), y.get("value")
            if (x.get("unit") and x.get("unit") == y.get("unit")
                and x.get("definition") and x.get("definition") == y.get("definition")
                and type(p) in (int, float) and type(q) in (int, float)
                and math.isfinite(p) and math.isfinite(q)):
                if not mismatch:
                    delta = q - p
        metrics.append({"name": key, "a": x, "b": y, "delta": delta})
    return {"comparable": not mismatch, "mismatch": mismatch, "counts": None if mismatch else dict(counts), "items": rows, "metrics": metrics}

def overview(history, runs):
    """Compare the actual adjacent merges; never substitute older measured runs."""
    pulls = sorted(history.get("pulls", []), key=lambda p: (p["merged_at"], p["number"]), reverse=True)
    current = pulls[0] if pulls else None
    previous = pulls[1] if len(pulls) > 1 else None
    def linked(merge):
        return [r for r in runs if merge and r["commit_sha"] == merge.get("merge_commit_sha")]
    a, b = linked(previous), linked(current)
    def grouped(rows):
        groups = {}
        for r in rows:
            key = (r.get("dataset_id") or r["conditions"].get("dataset_sha256") or "unknown",
                   r["conditions"].get("mode") or "unknown")
            groups.setdefault(key, []).append(r)
        return groups
    ag, bg = grouped(a), grouped(b)
    pairs = []
    for dataset, mode in sorted(ag.keys() | bg.keys()):
        left, right = ag.get((dataset, mode), []), bg.get((dataset, mode), [])
        x, y = (left[0] if len(left) == 1 else None), (right[0] if len(right) == 1 else None)
        pairs.append({"dataset_id": dataset, "mode": mode, "a_ids": [r["run_id"] for r in left],
                      "b_ids": [r["run_id"] for r in right], "a": x, "b": y,
                      "result": compare(x,y) if x and y else None})
    change = history.get("latest_change")
    if not (change and previous and current and change.get("a") == previous["merge_commit_sha"]
            and change.get("b") == current["merge_commit_sha"]):
        change = None
    return {"previous": previous, "current": current, "pairs": pairs,
            "previous_runs": len(a), "current_runs": len(b), "change": change}
