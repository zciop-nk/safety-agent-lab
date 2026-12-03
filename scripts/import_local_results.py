"""Copy the existing synthetic corpus and local results, never move the old DB.

Run once from the unified repo. Fail before writing on any conflicting file.
"""
import hashlib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT / ".course/chapter15-types/practice/safety-agent-lab"
NEW = ROOT / "data"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    folder = OLD / "data/pdf_types"
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if len(manifest) != 8 or sum(row["pages"] for row in manifest) != 15:
        raise RuntimeError("Expected original 8 synthetic PDF files / 15 pages")
    copies = [(folder / name, NEW / "pdf_types" / name) for name in ("manifest.json", "ground_truth.json")]
    names = set()
    for row in manifest:
        name = row["file"]
        if Path(name).name != name or name in names or not name.endswith(".pdf"):
            raise RuntimeError("Invalid manifest filename")
        names.add(name)
        src = folder / name
        if sha(src) != row["sha256"]:
            raise RuntimeError(f"PDF SHA mismatch: {name}")
        copies.append((src, NEW / "pdf_types" / name))
    for path in sorted((OLD / "data/results").glob("*")):
        if path.is_file() and path.suffix in (".json", ".py"):
            copies.append((path, NEW / "results" / path.name))
    # Preserve the tracked frozen reference as well. No raw files, env or DB copied.
    for src, dst in copies:
        if not src.is_file() or src.is_symlink():
            raise RuntimeError(f"Unexpected source: {src.name}")
        if dst.exists() and (not dst.is_file() or sha(src) != sha(dst)):
            raise RuntimeError(f"Conflicting destination, not overwritten: {dst}")
    for src, dst in copies:
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists():
            shutil.copy2(src, dst)
        if sha(src) != sha(dst):
            raise RuntimeError(f"Copy verification failed: {dst.name}")
    print(json.dumps({"status": "COPIED", "pdfs": len(names), "files": len(copies),
                      "old_db_untouched": True, "destination": str(NEW)}, ensure_ascii=True))


if __name__ == "__main__":
    main()
