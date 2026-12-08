#!/usr/bin/env python3
"""Review web pages the agent has read, and keep the good ones (decision 8, C2).

Every page the agent reads with `read_web_page` waits in data/web/pending/. Nothing joins the knowledge base
until a person approves it here.

    python3 tools/review_web_pages.py                 # list pages waiting for review
    python3 tools/review_web_pages.py --show ID       # read the start of one page
    python3 tools/review_web_pages.py --approve ID [ID ...]   # copy into context/web/ (then run ingest)
    python3 tools/review_web_pages.py --reject ID [ID ...]    # drop it; it won't be queued again
    python3 tools/review_web_pages.py --usage         # web searches used this month

After approving, update the database: .venv/bin/python -m nsf_agent.ingest && curl -X POST localhost:8100/reload
Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_STATE = PROJECT_ROOT / "data" / "web"
DEFAULT_SAVED = PROJECT_ROOT / "context" / "web"
ID_RE = re.compile(r"^[0-9a-f]{12}$")


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def pending(state: Path) -> list[dict]:
    items = []
    for p in sorted((state / "pending").glob("*.json")):
        try:
            items.append(load(p))
        except (OSError, ValueError):
            print(f"  ! unreadable queue file skipped: {p.name}", file=sys.stderr)
    return sorted(items, key=lambda d: d.get("fetched_at", ""))


def slug(text: str, n: int = 60) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (s[:n].rstrip("-") or "page")


def to_markdown(item: dict) -> str:
    title = " ".join(str(item.get("title", "")).split()) or item["url"]
    today = datetime.now().astimezone().strftime("%Y-%m-%d")
    return (f"# {title}\n\nSource: {item['url']}\n\nRetrieved {item.get('fetched_at', '?')} by the agent; "
            f"approved for the knowledge base on {today}.\n\n{item.get('text', '').strip()}\n")


def move(state: Path, pid: str, to: str) -> None:
    dest = state / to
    dest.mkdir(parents=True, exist_ok=True)
    os.replace(state / "pending" / f"{pid}.json", dest / f"{pid}.json")


def check_ids(ids: list[str], state: Path) -> list[str]:
    bad = [i for i in ids if not ID_RE.match(i)]
    if bad:
        raise SystemExit(f"error: not a page id (12 hex characters): {', '.join(bad)}")
    missing = [i for i in ids if not (state / "pending" / f"{i}.json").exists()]
    if missing:
        raise SystemExit(f"error: no pending page with id: {', '.join(missing)}")
    return ids


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Review web pages read by the agent.")
    ap.add_argument("--state", type=Path, default=DEFAULT_STATE, help=argparse.SUPPRESS)
    ap.add_argument("--saved", type=Path, default=DEFAULT_SAVED, help=argparse.SUPPRESS)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--show", metavar="ID")
    g.add_argument("--approve", nargs="+", metavar="ID")
    g.add_argument("--reject", nargs="+", metavar="ID")
    g.add_argument("--usage", action="store_true")
    args = ap.parse_args(argv)
    state = args.state

    if args.usage:
        try:
            u = load(state / "usage.json")
        except (OSError, ValueError):
            u = {}
        month = datetime.now(timezone.utc).strftime("%Y-%m")
        used = u.get("searches", 0) if u.get("month") == month else 0
        print(f"{month}: {used} web searches used (limit set by WEB_MONTHLY_LIMIT, default 900).")
        return 0

    if args.show:
        (pid,) = check_ids([args.show], state)
        item = load(state / "pending" / f"{pid}.json")
        print(f"{item['title']}\n{item['url']}\nAsked: {item.get('question', '')}\n")
        print(item.get("text", "")[:3000] + ("\n[...]" if len(item.get("text", "")) > 3000 else ""))
        return 0

    if args.approve:
        args.saved.mkdir(parents=True, exist_ok=True)
        for pid in check_ids(args.approve, state):
            item = load(state / "pending" / f"{pid}.json")
            out = args.saved / f"{slug(item.get('title') or item['url'])}-{pid}.md"
            out.write_text(to_markdown(item), encoding="utf-8")
            move(state, pid, "approved")
            print(f"approved {pid} -> {out.relative_to(PROJECT_ROOT) if out.is_relative_to(PROJECT_ROOT) else out}")
        print("Now update the database: .venv/bin/python -m nsf_agent.ingest && curl -X POST localhost:8100/reload")
        return 0

    if args.reject:
        for pid in check_ids(args.reject, state):
            move(state, pid, "rejected")
            print(f"rejected {pid}")
        return 0

    items = pending(state)
    if not items:
        print("No web pages waiting for review.")
        return 0
    print(f"{len(items)} page(s) waiting for review:\n")
    for it in items:
        print(f"  {it['id']}  {it.get('fetched_at', '')[:16]}  {it.get('title', '')[:70]}\n"
              f"                {it['url']}\n                asked: {it.get('question', '')[:90]}\n")
    print("Approve:  python3 tools/review_web_pages.py --approve ID   |   Reject: --reject ID   |   Read: --show ID")
    return 0


if __name__ == "__main__":
    sys.exit(main())
