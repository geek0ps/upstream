#!/usr/bin/env python3
"""Turn a published issue into a Buttondown email draft.

Reads content/posts/<date>.md, rewrites the release cards as plain Markdown
that reads well in an inbox, and creates a *draft* in Buttondown. Nothing is
sent: open Buttondown, check the draft and press Send.

    python scripts/email_draft.py content/posts/2026-12-07.md --dry-run
    BUTTONDOWN_API_KEY=... SITE_URL=https://you.github.io/upstream \\
        python scripts/email_draft.py content/posts/2026-12-07.md
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
API = "https://api.buttondown.com/v1"
LABELS = {
    "breaking": "🔴 Breaking",
    "notable": "🟡 Worth knowing",
    "fixes": "🟢 Safe to bump",
    "unclear": "⚪ Check the notes",
}
SHORTCODE = re.compile(r"\{\{<\s*release\s+(.*?)\s*>\}\}(.*?)\{\{<\s*/release\s*>\}\}", re.S)
ATTR = re.compile(r'(\w+)="([^"]*)"')


def split_front_matter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    _, fm, body = text.split("---", 2)
    return yaml.safe_load(fm) or {}, body.strip()


def to_email_markdown(body: str, repos: dict[str, str]) -> str:
    def card(m: re.Match) -> str:
        a = dict(ATTR.findall(m.group(1)))
        versions = a.get("versions", "").split()
        repo = repos.get(a.get("tool", ""), "")
        links = " · ".join(f"[{v}](https://github.com/{repo}/releases/tag/{v})" for v in versions)
        return "\n\n".join(
            [
                f"### {a.get('name', '')} {', '.join(versions)}",
                f"{LABELS.get(a.get('severity', ''), '')} · `{repo}`",
                m.group(2).strip(),
                f"Release notes: {links}",
            ]
        )

    return SHORTCODE.sub(card, body)


def api(method: str, path: str, key: str, payload: dict | None = None):
    req = urllib.request.Request(
        API + path,
        method=method,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={
            "Authorization": f"Token {key}",
            "Content-Type": "application/json",
            "User-Agent": "upstream-digest",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("post", help="path to the post, e.g. content/posts/2026-12-07.md")
    ap.add_argument("--dry-run", action="store_true", help="print the email instead of creating a draft")
    args = ap.parse_args()

    post = Path(args.post)
    meta, body = split_front_matter(post.read_text())
    if not meta:
        sys.exit(f"{post}: no front matter, not an issue")

    tools = yaml.safe_load((ROOT / "data" / "tools.yaml").read_text())["tools"]
    repos = {t["id"]: t["repo"] for t in tools}
    site = os.environ.get("SITE_URL", "").rstrip("/")
    web_url = f"{site}/posts/{post.stem}/" if site else ""

    subject = f"Upstream: {meta['title']}"
    parts = []
    if web_url:
        parts.append(f"*{meta.get('summary', '')} [Read it on the web]({web_url}).*")
    parts.append(to_email_markdown(body, repos))
    parts.append("---")
    parts.append(
        "Summaries are drafted with an LLM and reviewed by hand. "
        "Always read the linked release notes before you upgrade."
    )
    # Force Markdown mode; the body must not start with front matter.
    email_body = "<!-- buttondown-editor-mode: plaintext -->\n\n" + "\n\n".join(parts) + "\n"

    if args.dry_run:
        print(f"Subject: {subject}\n")
        print(email_body)
        return 0

    key = os.environ.get("BUTTONDOWN_API_KEY")
    if not key:
        print("BUTTONDOWN_API_KEY is not set; skipping the email draft.")
        return 0

    existing = api("GET", "/emails?" + urllib.parse.urlencode({"subject": subject}), key)
    if any(e.get("subject") == subject for e in existing.get("results", [])):
        print(f"An email called {subject!r} already exists in Buttondown; not creating another.")
        return 0

    created = api(
        "POST",
        "/emails",
        key,
        {
            "subject": subject,
            "body": email_body,
            "status": "draft",  # the API default sends immediately; never leave this out
            "description": meta.get("summary", ""),
            "canonical_url": web_url,
        },
    )
    print(f"Created Buttondown draft {created.get('id')}: {subject}")
    print("Open https://buttondown.com/emails to review it and press Send.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
