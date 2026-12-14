"""Load drafted criteria YAML, verify every excerpt against its cited PDF page."""
from __future__ import annotations
import re, yaml
from pathlib import Path
from ..config import DATA, POLICIES
from .policy_pdf import extract_pages

CRIT_DIR = DATA / "criteria"
_SQUASH = re.compile(r"\s+")


def squash(s: str) -> str:
    """Whitespace-insensitive, case-insensitive form (survives PDF line breaks)."""
    return _SQUASH.sub("", s).lower()


def load_policy_criteria(policy_key: str) -> dict:
    d = yaml.safe_load((CRIT_DIR / f"{policy_key}.yaml").read_text())
    for c in d["criteria"]:
        c.setdefault("status", "unverified")
        c.setdefault("ambiguity", "")
        c["policy_key"] = policy_key
        c["tracker_row"] = POLICIES[policy_key].tracker_row
        c["criterion_id"] = c.pop("id")
    return d


def load_all() -> dict[str, dict]:
    return {k: load_policy_criteria(k) for k in POLICIES if (CRIT_DIR / f"{k}.yaml").exists()}


def verify(policy_key: str) -> list[str]:
    d = load_policy_criteria(policy_key)
    pages = [squash(p) for p in extract_pages(policy_key)]
    problems = []
    ids = set()
    for c in d["criteria"]:
        cid = c["criterion_id"]
        if cid in ids: problems.append(f"{cid}: duplicate id")
        ids.add(cid)
        if len(c["excerpt"].split()) > 15:
            problems.append(f"{cid}: excerpt longer than 15 words ({len(c['excerpt'].split())})")
        pg = c["page"]
        if not (1 <= pg <= len(pages)):
            problems.append(f"{cid}: page {pg} out of range"); continue
        if squash(c["excerpt"]) not in pages[pg - 1]:
            hit = [i + 1 for i, p in enumerate(pages) if squash(c["excerpt"]) in p]
            problems.append(f"{cid}: excerpt not on page {pg}; found on pages {hit or 'none'}: {c['excerpt']!r}")
        if c["group"] not in d["groups"]:
            problems.append(f"{cid}: unknown group {c['group']}")
    for g, spec in d["groups"].items():
        if "parent" in spec and spec["parent"] not in d["groups"]:
            problems.append(f"group {g}: unknown parent {spec['parent']}")
    return problems


if __name__ == "__main__":
    bad = 0
    for k in load_all():
        probs = verify(k)
        n = len(load_policy_criteria(k)["criteria"])
        print(f"{k:34s} {n:3d} criteria, {len(probs)} problems")
        for p in probs: print("   -", p)
        bad += len(probs)
    raise SystemExit(1 if bad else 0)
