"""PDF -> per-page text -> whole clauses (no token splitting).

A clause is one paragraph / bullet / numbered item, kept whole with its page and
the nearest heading path. Pages are cached as JSON so extraction runs once.
"""
from __future__ import annotations
import json, re, logging
from pathlib import Path
import pdfplumber
from ..config import CORPUS, RAW, POLICIES

logging.getLogger("pdfminer").setLevel(logging.ERROR)
PAGES_DIR = CORPUS / "pages"

_BULLET = re.compile(r"^\s*(?:[•●▪◦\-–]|\(?[0-9]{1,2}[.)]|\(?[a-zA-Z][.)]|[ivxIVX]{1,4}[.)])\s+")
_HEADING = re.compile(r"^(?:[A-Z][A-Z0-9 ,&/()\-:]{4,80}|[A-Z][A-Za-z0-9 ,&/()\-]{3,60}:)\s*$")


def extract_pages(policy_key: str, force: bool = False) -> list[str]:
    out = PAGES_DIR / f"{policy_key}.json"
    if out.exists() and not force:
        return json.loads(out.read_text())["pages"]
    pol = POLICIES[policy_key]
    pages = []
    with pdfplumber.open(RAW / "policies" / pol.file) as pdf:
        for pg in pdf.pages:
            pages.append((pg.extract_text() or "").strip())
    PAGES_DIR.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"policy_key": policy_key, "file": pol.file, "pages": pages}))
    return pages


def full_text(policy_key: str) -> str:
    """Whole policy text with explicit page markers (baseline arm input)."""
    return "\n\n".join(f"[PAGE {i}]\n{t}" for i, t in enumerate(extract_pages(policy_key), 1))


def split_clauses(policy_key: str) -> list[dict]:
    clauses: list[dict] = []
    heading_path: list[str] = []
    for page_no, text in enumerate(extract_pages(policy_key), 1):
        cur: list[str] = []
        idx = 0

        def flush():
            nonlocal cur, idx
            body = " ".join(s.strip() for s in cur).strip()
            if len(body) >= 25:
                idx += 1
                clauses.append({
                    "policy_key": policy_key, "page": page_no, "ordinal": idx,
                    "section": " > ".join(heading_path[-3:]),
                    "text": re.sub(r"\s+", " ", body),
                    "clause_id": f"POL:{policy_key}#p{page_no}.{idx}",
                })
            cur = []

        for line in text.splitlines():
            s = line.strip()
            if not s:
                flush(); continue
            if _HEADING.match(s) and len(s.split()) <= 10:
                flush()
                heading_path = (heading_path + [s.rstrip(":")])[-4:] if len(heading_path) < 4 else [*heading_path[1:], s.rstrip(":")]
                continue
            if _BULLET.match(s) and cur:
                flush()
            cur.append(s)
        flush()
    return clauses
