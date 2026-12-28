"""The merged PRs per member, read from GitHub, for part 5 of the report.

The report is itself uploaded in one of the last PRs, so the number cannot be typed in advance.
Run this after every earlier PR was merged and right before the report's own PR is opened; the
sentence says up to which date it counts. Needs the GitHub CLI, signed in (read only).

Usage:  python3 scripts/pr_counts.py           # print the counts and the PRs without an approval
        python3 scripts/pr_counts.py --write   # also update the marked sentence in docs/report.md
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from datetime import date
from pathlib import Path

REPO = "yairogen1/shift-scheduling-agent"
REPORT = Path(__file__).resolve().parent.parent / "docs" / "report.md"
MEMBERS = {"yairogen1": "יאיר", "Hareltz123": "הראל", "Maoz2002": "מעוז"}
MARKED = re.compile(r"(<!-- pr-counts -->).*?(<!-- /pr-counts -->)", re.S)


def merged_prs() -> list[dict]:
    gh = shutil.which("gh") or str(Path.home() / ".local/bin/gh")
    out = subprocess.run([gh, "pr", "list", "--repo", REPO, "--state", "merged", "--limit", "500",
                          "--json", "number,author,reviews"],
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def unapproved(prs: list[dict]) -> list[int]:
    """PRs that nobody except their author approved."""
    return sorted(p["number"] for p in prs if not any(
        r["state"] == "APPROVED" and r["author"]["login"] != p["author"]["login"]
        for r in p["reviews"]))


def sentence(prs: list[dict], day: str) -> str:
    n = Counter(p["author"]["login"] for p in prs)
    if unknown := n.keys() - MEMBERS.keys():
        raise SystemExit(f"PRs by an unknown author: {sorted(unknown)}")
    missing = unapproved(prs)
    approved = ("כולם אחרי אישור של חבר קבוצה אחר" if not missing
                else f"{len(prs) - len(missing)} מהם אחרי אישור של חבר קבוצה אחר")
    who = ", ".join(f"{name} {n[login]}" for login, name in MEMBERS.items())
    return f"{len(prs)} PRs מוזגו עד {day}, {approved}: {who}."


def main() -> None:
    prs = merged_prs()
    text = sentence(prs, date.today().isoformat())
    print(text)
    print("without an approval by another member:", unapproved(prs) or "none")
    if "--write" in sys.argv[1:]:
        old = REPORT.read_text(encoding="utf-8")
        if len(MARKED.findall(old)) != 1:
            raise SystemExit("docs/report.md must have exactly one pr-counts mark")
        new = MARKED.sub(lambda m: m[1] + text + m[2], old)
        REPORT.write_text(new, encoding="utf-8")
        print("updated docs/report.md; now run: python3 scripts/build_report.py")


if __name__ == "__main__":
    main()
