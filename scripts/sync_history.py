"""Read merged main PRs for our repository only. No writes to GitHub."""
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

REPO = "zciop-nk/safety-agent-lab"
DEST = Path(__file__).resolve().parents[1] / "data" / "history.json"

def fetch(endpoint):
    token = os.getenv("GITHUB_TOKEN")
    if token:
        req = Request("https://api.github.com/" + endpoint, headers={
            "Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
            "User-Agent": "safety-agent-lab", "X-GitHub-Api-Version": "2022-11-28"})
        with urlopen(req, timeout=20) as response:
            return json.load(response)
    result = subprocess.run(["gh", "api", endpoint], check=True, capture_output=True, encoding="utf-8")
    return json.loads(result.stdout)

def fetch_page(page):
    return fetch(f"repos/{REPO}/pulls?state=closed&base=main&per_page=100&page={page}")

def main():
    pulls = []
    page = 1
    while True:
        rows = fetch_page(page)
        if not isinstance(rows, list):
            raise ValueError("invalid GitHub response")
        for r in rows:
            if r.get("merged_at") and r.get("base", {}).get("ref") == "main":
                pulls.append({k: r.get(k) for k in ("number", "title", "merged_at", "merge_commit_sha", "html_url")})
        if len(rows) < 100:
            break
        page += 1
    pulls.sort(key=lambda p: (p["merged_at"], p["number"]), reverse=True)
    change = None
    if len(pulls) >= 2:
        a,b = pulls[1]["merge_commit_sha"],pulls[0]["merge_commit_sha"]
        try:
            diff = fetch(f"repos/{REPO}/compare/{a}...{b}")
            change = {"a": a, "b": b, "status": diff.get("status"),
                      "files": [{k:f.get(k) for k in ("filename","status","additions","deletions")} for f in diff.get("files",[])],
                      "may_be_truncated": len(diff.get("files",[])) >= 300}
        except (OSError, ValueError, subprocess.SubprocessError):
            change = {"a":a,"b":b,"status":"unavailable","files":[]}
    payload = {"latest_change":change,"status": "synced", "repository": REPO, "synced_at": datetime.now(timezone.utc).isoformat(),
               "pulls": sorted(pulls, key=lambda p: p["merged_at"], reverse=True)}
    DEST.parent.mkdir(parents=True, exist_ok=True)
    temp = DEST.with_suffix(".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(DEST)
    print(f"merged PRs: {len(pulls)}")

if __name__ == "__main__":
    main()
