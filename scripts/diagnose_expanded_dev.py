"""Read-only failure diagnosis from the frozen expanded DEV report."""
import json
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
REPORT=ROOT/"data/expanded-dev-v1/results/baseline-20261203T153657290877Z.json"
def main():
    report=json.loads(REPORT.read_text(encoding="utf-8"))
    items=report["items"]
    print(json.dumps({"extraction":report["extraction"],"failures_by_group":dict(Counter(r["group"] for r in items if r["failure"]))},ensure_ascii=False,indent=2))
    # Show actual retrieved content, not guessed reasons. No labels passed to runtime.
    for group in ("chart","ocr","multilingual","complex","table"):
        rows=[r for r in items if r["group"]==group and r["failure"]]
        for row in rows[:3]:
            pred=row["prediction"]
            print(json.dumps({"question_id":row["question_id"],"expected":row["expected"],"failure":row["failure"],
                "hits":[{k:h[k] for k in ("document_id","page","content_type","content")} for h in pred["hits"][:3]],
                "review":pred.get("review",{}).get("withheld",[])},ensure_ascii=False,indent=2))
if __name__=="__main__":
    main()
