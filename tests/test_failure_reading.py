"""The hand classification covers exactly the runs the frozen grader failed, and the report,
the reading file and the landing page give its counts."""

from eval.failure_reading import COURSE, OUTSIDE, counts, read
from eval.report import load_results
from scripts.build_landing import DOCS, short_name
from scripts.model_selection import FINAL_DIR
from ui.model_choice import chosen_label


def test_every_failed_run_of_the_chosen_model_is_classified_once():
    assert short_name(chosen_label()) == "Nemotron 3.5 Super"
    records = load_results(FINAL_DIR)[chosen_label()]
    graded = [r for r in records if r["correct"] is not None]
    failed = sorted((r["id"], r["run"]) for r in graded if not r["correct"])
    assert sorted((r["id"], int(r["run"])) for r in read(FINAL_DIR)) == failed
    assert (len(graded) - len(failed), len(graded)) == (171, 189)  # the official score


def test_the_report_and_the_page_give_the_same_counts():
    n = counts(FINAL_DIR)
    report = (DOCS / "report.md").read_text(encoding="utf-8")
    page = (DOCS / "index.html").read_text(encoding="utf-8")
    for key, (_, hebrew) in {**COURSE, **OUTSIDE}.items():
        assert f"{hebrew} {n[key]}" in page, key
        assert f"{hebrew} | {n[key]} |" in report, key


def test_the_reading_file_lists_every_class_count():
    n = counts(FINAL_DIR)
    text = (FINAL_DIR / "reading.md").read_text(encoding="utf-8")
    for key, (english, _) in {**COURSE, **OUTSIDE}.items():
        assert f"| {english} | {n[key]} |" in text, key
