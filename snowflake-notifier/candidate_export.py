"""Write notifier items to the brain inbox, one JSON file per item.

Install next to notify_snowflake_releases.py. Does nothing unless INBOX_DIR is set.
"""

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

EXCERPT_CHARS = 4000


def candidate_id(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()[:12]


def export_candidates(items: list, inbox_dir) -> int:
    """Write the items that are not in the inbox yet. Return how many were written."""
    inbox = Path(inbox_dir)
    inbox.mkdir(parents=True, exist_ok=True)
    written = 0
    for item in items:
        cid = candidate_id(item["url"])
        target = inbox / f"{cid}.json"
        if target.exists():
            continue
        candidate = {
            "schema": 1,
            "id": cid,
            "title": item["title"],
            "url": item["url"],
            "source": item["source"],
            "published_at": item["published_at"].date().isoformat(),
            "collected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "score": item["score"],
            "keywords": item["matched"],
            "local_summary": item.get("summary", ""),
            "excerpt": item.get("raw_text", "")[:EXCERPT_CHARS],
        }
        # Rename last, so the router never reads a half-written file.
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(candidate, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, target)
        written += 1
    return written
