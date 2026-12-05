#!/usr/bin/env python3
"""Turn a published issue into a Buttondown email draft.

Reads content/posts/<date>.md and builds a styled HTML email (inline styles,
so it survives Gmail and Outlook), then saves it in Buttondown as a *draft*.
Nothing is sent: open Buttondown, check the draft and press Send.

    python scripts/email_draft.py content/posts/2026-12-07.md --html preview.html
    BUTTONDOWN_API_KEY=... SITE_URL=https://you.github.io/upstream \\
        python scripts/email_draft.py content/posts/2026-12-07.md
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import markdown
import yaml

ROOT = Path(__file__).resolve().parent.parent
API = "https://api.buttondown.com/v1"

FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,monospace"
FG, MUTED, BORDER, SUBTLE, ACCENT = "#1f2328", "#59636e", "#d1d9e0", "#f6f8fa", "#0969da"
SEV = {
    # key: (section heading, label, colour, background)
    "breaking": ("Breaking changes", "Breaking", "#d1242f", "#ffebe9"),
    "notable": ("Worth knowing", "Worth knowing", "#9a6700", "#fff8c5"),
    "fixes": ("Safe to bump", "Safe to bump", "#1a7f37", "#dafbe1"),
    "unclear": ("Check the release notes", "Check notes", "#59636e", "#f6f8fa"),
}
SHORTCODE = re.compile(r"\{\{<\s*release\s+(.*?)\s*>\}\}(.*?)\{\{<\s*/release\s*>\}\}", re.S)
ATTR = re.compile(r'(\w+)="([^"]*)"')


# ---------------------------------------------------------------- parsing


def split_front_matter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    _, fm, body = text.split("---", 2)
    return yaml.safe_load(fm) or {}, body.strip()


def parse_cards(body: str) -> list[dict]:
    """Each release card: its attributes plus headline, bullets, action, extra text."""
    cards = []
    for m in SHORTCODE.finditer(body):
        card = dict(ATTR.findall(m.group(1)))
        card.update(headline="", bullets=[], action="", extra=[])
        for block in re.split(r"\n\s*\n", m.group(2).strip()):
            block = block.strip()
            lines = block.splitlines()
            if all(l.lstrip().startswith(("- ", "* ")) for l in lines):
                card["bullets"] += [l.lstrip()[2:].strip() for l in lines]
            elif block.startswith(">"):
                text = " ".join(l.lstrip("> ").strip() for l in lines)
                card["action"] = re.sub(r"^\*\*What to do:\*\*\s*", "", text)
            elif not card["headline"] and re.fullmatch(r"\*\*(.+)\*\*", block, re.S):
                card["headline"] = block[2:-2].strip()
            elif block:
                card["extra"].append(block)
        cards.append(card)
    return cards


# ---------------------------------------------------------------- HTML


def inline(md: str) -> str:
    """Markdown to inline HTML with email-safe styles."""
    out = markdown.markdown(md.strip())
    out = re.sub(r"^<p>(.*)</p>$", r"\1", out, flags=re.S)
    out = out.replace(
        "<code>",
        f'<code style="font-family:{MONO};font-size:13px;background:{SUBTLE};'
        f'border-radius:4px;padding:1px 5px;">',
    )
    return out.replace("<a ", f'<a style="color:{ACCENT};text-decoration:none;" ')


def pill(text: str, colour: str, bg: str) -> str:
    return (
        f'<span style="display:inline-block;font-size:12px;font-weight:600;line-height:20px;'
        f'padding:0 9px;border-radius:999px;color:{colour};background:{bg};'
        f'border:1px solid {colour}33;white-space:nowrap;">{html.escape(text)}</span>'
    )


def tag(version: str, url: str) -> str:
    return (
        f'<a href="{html.escape(url)}" style="display:inline-block;font-family:{MONO};font-size:13px;'
        f'font-weight:600;color:{ACCENT};background:#ddf4ff;border-radius:6px;padding:1px 7px;'
        f'text-decoration:none;">{html.escape(version)}</a>'
    )


def render_card(c: dict, repos: dict[str, str], web_url: str) -> str:
    sev = c.get("severity", "unclear")
    _, label, colour, bg = SEV.get(sev, SEV["unclear"])
    repo = repos.get(c.get("tool", ""), "")
    versions = c.get("versions", "").split()
    notes = f"https://github.com/{repo}/releases/tag/"
    also = ""
    if len(versions) > 1:
        links = ", ".join(
            f'<a href="{notes}{html.escape(v)}" style="color:{MUTED};font-family:{MONO};">{html.escape(v)}</a>'
            for v in versions[1:]
        )
        also = f" &nbsp;·&nbsp; also {links}"

    parts = [
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="border:1px solid {BORDER};border-top:3px solid {colour};border-radius:8px;'
        f'border-collapse:separate;margin:0 0 16px;background:#ffffff;">',
        '<tr><td style="padding:14px 18px 4px;">',
        f'<span style="font-size:18px;font-weight:700;color:{FG};">{html.escape(c.get("name", ""))}</span>'
        f"&nbsp; {tag(versions[0], notes + versions[0]) if versions else ''}&nbsp; {pill(label, colour, bg)}",
        f'<div style="font-size:12px;color:{MUTED};margin-top:4px;font-family:{MONO};">'
        f"{html.escape(repo)}{also}</div>",
        "</td></tr>",
        '<tr><td style="padding:8px 18px 4px;">',
    ]
    if c["headline"]:
        parts.append(
            f'<div style="font-size:16px;font-weight:700;color:{FG};line-height:1.4;margin:0 0 8px;">'
            f'{inline(c["headline"])}</div>'
        )
    if c["bullets"]:
        parts.append(f'<ul style="margin:0 0 12px;padding-left:20px;color:{FG};">')
        parts += [
            f'<li style="margin:0 0 6px;font-size:15px;line-height:1.5;">{inline(b)}</li>' for b in c["bullets"]
        ]
        parts.append("</ul>")
    for e in c["extra"]:
        parts.append(f'<p style="margin:0 0 12px;font-size:15px;line-height:1.5;color:{FG};">{inline(e)}</p>')
    if c["action"]:
        box_bg, box_border = (bg, colour + "55") if sev == "breaking" else ("#ddf4ff", ACCENT + "44")
        parts.append(
            f'<div style="margin:0 0 12px;padding:10px 14px;border-radius:6px;background:{box_bg};'
            f'border:1px solid {box_border};font-size:14px;line-height:1.5;color:{FG};">'
            f'<strong>What to do:</strong> {inline(c["action"])}</div>'
        )
    parts.append("</td></tr>")
    parts.append(
        f'<tr><td style="padding:10px 18px;background:{SUBTLE};border-top:1px solid {BORDER};'
        f'border-radius:0 0 8px 8px;font-size:13px;">'
        f'<a href="{notes}{html.escape(versions[0] if versions else "")}" style="color:{ACCENT};'
        f'text-decoration:none;font-weight:600;">Release notes →</a>'
        + (f' &nbsp;<span style="color:{BORDER};">|</span>&nbsp; <a href="{web_url}#{c.get("tool", "")}" '
           f'style="color:{MUTED};text-decoration:none;">View on the web</a>' if web_url else "")
        + "</td></tr></table>"
    )
    return "".join(parts)


def render_email(meta: dict, cards: list[dict], repos: dict[str, str], web_url: str) -> str:
    updates = meta.get("updates") or []
    counts = {s: sum(u.get("severity") == s for u in updates) for s in SEV}
    n_rel = sum(len(u.get("versions", [])) for u in updates)

    out = [f'<div style="font-family:{FONT};color:{FG};max-width:640px;margin:0 auto;">']

    # Header
    out.append(
        f'<p style="margin:0 0 4px;font-size:12px;font-weight:700;letter-spacing:.08em;'
        f'text-transform:uppercase;color:#1a7f37;">Upstream · weekly release digest</p>'
        f'<h1 style="margin:0 0 6px;font-size:26px;line-height:1.25;color:{FG};">{html.escape(meta["title"])}</h1>'
        f'<p style="margin:0 0 14px;font-size:15px;color:{MUTED};">{n_rel} releases across {len(updates)} tools.'
        + (f' <a href="{web_url}" style="color:{ACCENT};text-decoration:none;">Read it on the web →</a>' if web_url else "")
        + "</p>"
    )
    out.append(
        '<p style="margin:0 0 20px;">'
        + " ".join(pill(f"{counts[s]} {SEV[s][1].lower()}", SEV[s][2], SEV[s][3]) for s in SEV if counts[s])
        + "</p>"
    )

    # At a glance
    out.append(
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="border:1px solid {BORDER};border-radius:8px;border-collapse:separate;margin:0 0 28px;">'
        f'<tr><td colspan="3" style="padding:10px 14px;background:{SUBTLE};border-bottom:1px solid {BORDER};'
        f'border-radius:8px 8px 0 0;font-size:14px;font-weight:700;">At a glance</td></tr>'
    )
    for i, u in enumerate(updates):
        _, _, colour, _ = SEV.get(u.get("severity"), SEV["unclear"])
        versions = u.get("versions", [])
        more = f' <span style="color:{MUTED};font-size:12px;">+{len(versions) - 1}</span>' if len(versions) > 1 else ""
        top = f"border-top:1px solid {BORDER};" if i else ""
        out.append(
            f'<tr><td width="10" style="padding:10px 0 10px 14px;{top}vertical-align:top;">'
            f'<span style="display:inline-block;width:10px;height:10px;border-radius:50%;background:{colour};margin-top:5px;"></span></td>'
            f'<td style="padding:10px 10px;{top}vertical-align:top;white-space:nowrap;font-size:14px;">'
            f'<strong>{html.escape(u.get("name", ""))}</strong><br>'
            f'<span style="font-family:{MONO};font-size:12px;color:{ACCENT};">{html.escape(versions[0] if versions else "")}</span>{more}</td>'
            f'<td style="padding:10px 14px 10px 0;{top}vertical-align:top;font-size:14px;color:{MUTED};line-height:1.45;">'
            f'{inline(u.get("headline", ""))}</td></tr>'
        )
    out.append("</table>")

    # Sections
    for sev, (heading, _, colour, _) in SEV.items():
        group = [c for c in cards if c.get("severity") == sev]
        if not group:
            continue
        out.append(
            f'<h2 style="margin:8px 0 12px;font-size:19px;color:{FG};">'
            f'<span style="display:inline-block;width:10px;height:10px;border-radius:50%;background:{colour};'
            f'margin-right:8px;vertical-align:middle;"></span>{heading}</h2>'
        )
        out += [render_card(c, repos, web_url) for c in group]

    out.append(
        f'<p style="margin:24px 0 0;padding-top:16px;border-top:1px solid {BORDER};font-size:13px;'
        f'color:{MUTED};line-height:1.5;">Summaries are drafted with an LLM and reviewed by hand. '
        f"Always read the linked release notes before you upgrade. Want a tool added? Just reply.</p>"
    )
    out.append("</div>")
    return "\n".join(out)


# ---------------------------------------------------------------- Buttondown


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
    ap.add_argument("--html", metavar="FILE", help="write the email to FILE instead of creating a draft")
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
    email_html = render_email(meta, parse_cards(body), repos, web_url)

    if args.html:
        Path(args.html).write_text(
            f"<!doctype html><meta charset=utf-8><title>{html.escape(subject)}</title>"
            f'<body style="background:#f6f8fa;padding:24px;"><div style="background:#fff;'
            f'max-width:680px;margin:0 auto;padding:24px;border-radius:8px;">{email_html}</div>'
        )
        print(f"Subject: {subject}\nWrote {args.html}")
        return 0

    key = os.environ.get("BUTTONDOWN_API_KEY")
    if not key:
        print("BUTTONDOWN_API_KEY is not set; skipping the email draft.")
        return 0

    payload = {
        "subject": subject,
        # Fancy mode: Buttondown keeps the HTML as written.
        "body": "<!-- buttondown-editor-mode: fancy -->\n" + email_html,
        "status": "draft",  # the API default sends immediately; never leave this out
        "description": meta.get("summary", ""),
        "canonical_url": web_url,
    }
    existing = api("GET", "/emails?" + urllib.parse.urlencode({"subject": subject}), key)
    match = [e for e in existing.get("results", []) if e.get("subject") == subject]
    if match:
        email = match[0]
        if email.get("status") != "draft":
            print(f"{subject!r} is already {email.get('status')} in Buttondown; leaving it alone.")
            return 0
        api("PATCH", f"/emails/{email['id']}", key, payload)
        print(f"Updated the existing Buttondown draft {email['id']}: {subject}")
        print("Open https://buttondown.com/emails to review it and press Send.")
        return 0

    created = api("POST", "/emails", key, payload)
    print(f"Created Buttondown draft {created.get('id')}: {subject}")
    print("Open https://buttondown.com/emails to review it and press Send.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
