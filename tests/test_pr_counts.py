"""The sentence about merged PRs in the report comes from GitHub data, not from a plan."""

import pytest

from scripts import pr_counts


def pr(number, author, *reviews):
    return {"number": number, "author": {"login": author},
            "reviews": [{"author": {"login": who}, "state": state} for who, state in reviews]}


PRS = [pr(1, "yairogen1", ("Maoz2002", "APPROVED")),
       pr(2, "Hareltz123", ("yairogen1", "COMMENTED"), ("yairogen1", "APPROVED")),
       pr(3, "Maoz2002", ("yairogen1", "APPROVED"))]


def test_counts_per_member():
    assert pr_counts.sentence(PRS, "2027-01-01") == (
        "3 PRs מוזגו עד 2027-01-01, כולם אחרי אישור של חבר קבוצה אחר: יאיר 1, הראל 1, מעוז 1.")


def test_a_comment_or_an_own_approval_is_not_an_approval():
    prs = [*PRS, pr(4, "Maoz2002", ("Maoz2002", "APPROVED")),
           pr(5, "Maoz2002", ("yairogen1", "COMMENTED"))]
    assert pr_counts.unapproved(prs) == [4, 5]
    assert "3 מהם אחרי אישור" in pr_counts.sentence(prs, "2027-01-01")


def test_an_unknown_author_stops_the_count():
    with pytest.raises(SystemExit):
        pr_counts.sentence([pr(1, "someone")], "2027-01-01")


def test_the_report_has_one_marked_sentence():
    assert len(pr_counts.MARKED.findall(pr_counts.REPORT.read_text(encoding="utf-8"))) == 1
