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

MONO = "'SF Mono',SFMono-Regular,Menlo,Consolas,'Liberation Mono',monospace"
BG, PANEL, LINE = "#0a0d12", "#0f141b", "#1f2733"
FG, BRIGHT, DIM, CYAN, GREEN, PURPLE = "#c9d1d9", "#f0f6fc", "#6e7a8a", "#79c0ff", "#3fb950", "#d2a8ff"
SEV = {
    # key: (section heading, marker, bullet, colour)
    "breaking": ("Breaking changes", "[!]", "-", "#ff7b72"),
    "notable": ("Worth knowing", "[~]", "~", "#e3b341"),
    "fixes": ("Safe to bump", "[✓]", "+", "#3fb950"),
    "unclear": ("Check the release notes", "[?]", "-", "#6e7a8a"),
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
# Email clients ignore stylesheets, so everything is inline and table-based.
# bgcolor attributes are set as well as CSS so Outlook keeps the dark panel.


def inline(md: str) -> str:
    """Markdown to inline HTML with email-safe styles."""
    out = markdown.markdown(md.strip())
    out = re.sub(r"^<p>(.*)</p>$", r"\1", out, flags=re.S)
    out = out.replace("<code>", f'<code style="font-family:{MONO};color:{PURPLE};font-size:13px;">')
    out = out.replace("<strong>", f'<strong style="color:{BRIGHT};">')
    return out.replace("<a ", f'<a style="color:{CYAN};text-decoration:none;" ')


def esc(t: str) -> str:
    return html.escape(t or "")


def marker(sev: str) -> str:
    _, mk, _, colour = SEV.get(sev, SEV["unclear"])
    return f'<span style="color:{colour};font-weight:700;">{mk}</span>'


def render_card(c: dict, repos: dict[str, str], web_url: str) -> str:
    sev = c.get("severity", "unclear")
    _, _, bullet, colour = SEV.get(sev, SEV["unclear"])
    repo = repos.get(c.get("tool", ""), "")
    versions = c.get("versions", "").split()
    notes = f"https://github.com/{repo}/releases/tag/"
    newest = versions[0] if versions else ""
    older = f' <span style="color:{DIM};">+{len(versions) - 1} older</span>' if len(versions) > 1 else ""

    rows = [
        f'<div style="font-size:15px;line-height:1.5;">{marker(sev)} '
        f'<strong style="color:{BRIGHT};">{esc(c.get("name"))}</strong> '
        f'<a href="{notes}{esc(newest)}" style="color:{CYAN};font-weight:700;text-decoration:none;">{esc(newest)}</a>{older}</div>',
        f'<div style="font-size:12px;color:{DIM};margin:2px 0 10px;">{esc(repo)}</div>',
    ]
    if c["headline"]:
        rows.append(f'<div style="font-size:14px;font-weight:700;color:{BRIGHT};margin:0 0 8px;line-height:1.5;">{inline(c["headline"])}</div>')
    for b in c["bullets"]:
        rows.append(
            f'<table role="presentation" cellpadding="0" cellspacing="0" width="100%"><tr>'
            f'<td width="18" valign="top" style="color:{colour};font-weight:700;font-size:14px;line-height:1.6;">{bullet}</td>'
            f'<td style="color:{FG};font-size:14px;line-height:1.6;padding-bottom:4px;">{inline(b)}</td></tr></table>'
        )
    for e in c["extra"]:
        rows.append(f'<div style="color:{FG};font-size:14px;line-height:1.6;margin:0 0 6px;">{inline(e)}</div>')
    if c["action"]:
        rows.append(
            f'<div style="margin:10px 0 4px;padding:8px 12px;border:1px dashed {colour};border-radius:6px;'
            f'font-size:13px;line-height:1.55;color:{FG};"><strong style="color:{colour};">What to do:</strong> '
            f'{inline(c["action"])}</div>'
        )
    links = [f'<a href="{notes}{esc(newest)}" style="color:{CYAN};text-decoration:none;">[release notes ↗]</a>']
    links += [f'<a href="{notes}{esc(v)}" style="color:{DIM};text-decoration:none;">{esc(v)}</a>' for v in versions[1:]]
    if web_url:
        links.append(f'<a href="{web_url}#{esc(c.get("tool"))}" style="color:{DIM};text-decoration:none;">[web]</a>')
    rows.append(f'<div style="font-size:12px;margin-top:8px;">{" &nbsp; ".join(links)}</div>')

    return (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="{PANEL}" '
        f'style="background:{PANEL};border:1px solid {LINE};border-left:3px solid {colour};border-radius:8px;'
        f'border-collapse:separate;margin:0 0 12px;"><tr><td style="padding:14px 16px 12px;font-family:{MONO};">'
        + "".join(rows) + "</td></tr></table>"
    )


def render_email(meta: dict, cards: list[dict], repos: dict[str, str], web_url: str, date: str, site_url: str = "") -> str:
    updates = meta.get("updates") or []
    counts = {s: sum(u.get("severity") == s for u in updates) for s in SEV}
    n_rel = sum(len(u.get("versions", [])) for u in updates)
    tally = " ".join(
        f'<span style="color:{SEV[s][3]};font-weight:700;">{SEV[s][1][1]}{counts[s]}</span>' for s in SEV if counts[s]
    )

    out = [
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="{BG}" '
        f'style="background:{BG};border-radius:10px;"><tr><td style="padding:24px 22px;font-family:{MONO};color:{FG};">',
        # header
        f'<div style="font-size:15px;font-weight:700;color:{BRIGHT};margin:0 0 18px;">'
        + (f'<img src="{site_url}/logo-email.png" width="22" height="22" alt="" '
           f'style="vertical-align:-5px;margin-right:8px;border:0;">' if site_url else "")
        + f'upstream<span style="color:{GREEN};">_</span></div>',
        f'<div style="font-size:13px;color:{FG};"><span style="color:{GREEN};font-weight:700;">~ $</span> upstream --week {esc(date)}</div>',
        f'<div style="font-size:24px;line-height:1.25;font-weight:700;color:{BRIGHT};margin:8px 0 6px;">{esc(meta["title"])}</div>',
        f'<div style="font-size:13px;color:{FG};margin:0 0 20px;"><span style="color:{DIM};">#</span> '
        f"{n_rel} releases · {len(updates)} tools · {tally}"
        + (f' · <a href="{web_url}" style="color:{CYAN};text-decoration:none;">read on the web ↗</a>' if web_url else "")
        + "</div>",
        # at a glance
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="{PANEL}" '
        f'style="background:{PANEL};border:1px solid {LINE};border-radius:8px;border-collapse:separate;margin:0 0 8px;">'
        f'<tr><td colspan="3" style="padding:8px 14px;border-bottom:1px solid {LINE};font-size:12px;color:{DIM};">'
        f'<span style="color:#ff5f57;">&#9679;</span> <span style="color:#febc2e;">&#9679;</span> '
        f'<span style="color:#28c840;">&#9679;</span> &nbsp;at a glance</td></tr>',
    ]
    for u in updates:
        versions = u.get("versions", [])
        more = f' <span style="color:{DIM};">+{len(versions) - 1}</span>' if len(versions) > 1 else ""
        out.append(
            f'<tr><td width="34" valign="top" style="padding:6px 0 6px 14px;font-size:13px;">{marker(u.get("severity"))}</td>'
            f'<td valign="top" style="padding:6px 10px;font-size:13px;white-space:nowrap;">'
            f'<strong style="color:{BRIGHT};">{esc(u.get("name"))}</strong><br>'
            f'<span style="color:{CYAN};">{esc(versions[0] if versions else "")}</span>{more}</td>'
            f'<td valign="top" style="padding:6px 14px 6px 0;font-size:13px;color:{DIM};line-height:1.5;">{inline(u.get("headline", ""))}</td></tr>'
        )
    out.append("</table>")

    for sev, (heading, _, _, colour) in SEV.items():
        group = [c for c in cards if c.get("severity") == sev]
        if not group:
            continue
        out.append(
            f'<div style="font-size:14px;font-weight:700;letter-spacing:.04em;color:{colour};margin:28px 0 12px;">'
            f'<span style="color:{DIM};">##</span> {heading.upper()} <span style="color:{DIM};">({len(group)})</span></div>'
        )
        out += [render_card(c, repos, web_url) for c in group]

    out.append(
        f'<div style="margin-top:24px;padding-top:14px;border-top:1px dashed {LINE};font-size:12px;color:{DIM};line-height:1.6;">'
        f"# summaries are drafted with an LLM and reviewed by hand.<br>"
        f"# always read the linked release notes before you upgrade.<br>"
        f"# want a tool added? just reply.</div>"
    )
    out.append("</td></tr></table>")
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
    email_html = render_email(meta, parse_cards(body), repos, web_url, post.stem, site)

    if args.html:
        Path(args.html).write_text(
            f"<!doctype html><meta charset=utf-8><title>{html.escape(subject)}</title>"
            f'<body style="background:#e9ecef;padding:24px;margin:0;"><div style="max-width:680px;margin:0 auto;">{email_html}</div>'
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
