import tomllib
from string import Template

from eval.report import load_results, wilson
from scripts import build_landing


def test_overlap():
    assert build_landing.overlap((0.85, 0.98), (0.87, 0.99))
    assert not build_landing.overlap((0.5, 0.6), (0.7, 0.9))


def test_comparison_svg_marks_chosen_model_and_leader():
    models = [
        {"label": "A (free)", "short": "A", "c": 50, "n": 53, "lo": 0.85, "hi": 0.98},
        {"label": "B (free)", "short": "B", "c": 51, "n": 53, "lo": 0.87, "hi": 0.99},
    ]
    svg = build_landing.comparison_svg(models, chosen="B (free)", leader="A (free)")
    assert svg.startswith("<svg") and svg.endswith("</svg>")
    assert "B (chosen)" in svg and "A (top score)" in svg
    assert "A (chosen, top score)" in build_landing.comparison_svg(models, "A (free)", "A (free)")
    assert "50/53" in svg and "51/53" in svg


def test_template_fields_match(tmp_path, monkeypatch):
    """Every $field in the template is filled, and the page shows the measured numbers."""
    monkeypatch.setattr(build_landing, "ASSETS", tmp_path)
    fields = build_landing.build(build_landing.RESULTS_DIR)
    page = Template(build_landing.TEMPLATE.read_text(encoding="utf-8")).substitute(fields)
    assert "$" not in page
    for label, recs in load_results().items():
        graded = [r for r in recs if r["correct"] is not None and r["run"] == 1]
        c = sum(r["correct"] for r in graded)
        assert f"{c}/{len(graded)}" in page, label
    assert "nerfies.github.io" in page  # template credit (CC BY-SA)


def test_the_chosen_model_comes_from_the_config_not_from_the_score(tmp_path, monkeypatch):
    """Gemini leads the weighted table; the page shows Super as chosen and says so openly."""
    monkeypatch.setattr(build_landing, "ASSETS", tmp_path)
    fields = build_landing.build(build_landing.RESULTS_DIR / "final")
    shown = {k: fields[f"chosen_{k}"] for k in ("model", "cr", "ci", "median", "score")}
    assert shown == {"model": "Nemotron 3.5 Super", "cr": "55/63", "ci": "[0.77, 0.93]",
                     "median": "12.5", "score": "4.40"}
    assert "Gemini 3.5 Flash-Lite" in fields["ranking_note"] and "4.86" in fields["ranking_note"]
    selected = [r for r in fields["results_rows"].split("<tr") if "is-selected-model" in r]
    assert len(selected) == 1 and "Super" in selected[0] and "<td>50/63</td>" in selected[0]


def test_md_table_reads_the_first_table_after_a_heading(tmp_path):
    md = tmp_path / "r.md"
    md.write_text("# T\n\n| a | b |\n|---|---|\n| 1 | x |\n\n## Summary\n\n"
                  "| method | correct |\n|---|---|\n| csp | 6/6 |\n| agent | 5/6 |\n\ntail\n",
                  encoding="utf-8")
    assert build_landing.md_table(md) == [{"a": "1", "b": "x"}]
    assert build_landing.md_table(md, after="## Summary") == [
        {"method": "csp", "correct": "6/6"}, {"method": "agent", "correct": "5/6"}]


def test_page_shows_csp_comparison_and_monte_carlo(tmp_path, monkeypatch):
    """The phase-2 section copies its numbers from the two result files."""
    monkeypatch.setattr(build_landing, "ASSETS", tmp_path)
    fields = build_landing.build(build_landing.RESULTS_DIR)
    page = Template(build_landing.TEMPLATE.read_text(encoding="utf-8")).substitute(fields)
    summary = build_landing.md_table(build_landing.RESULTS_DIR / "csp_comparison.md",
                                     after="## Summary")
    assert len(summary) == 4
    for row in summary:
        assert f"<td>{row['correct']}</td>" in page
    for row in build_landing.md_table(build_landing.RESULTS_DIR / "monte_carlo.md"):
        assert row["events handled"] in page
    assert (tmp_path / "csp_comparison.svg").exists()


def test_holdout_is_shown_apart_from_the_development_set(tmp_path, monkeypatch):
    monkeypatch.setattr(build_landing, "ASSETS", tmp_path)
    data = tomllib.loads(build_landing.HOLDOUT.read_text(encoding="utf-8"))
    rows = build_landing.holdout_section()["holdout_rows"]
    fields = build_landing.build(build_landing.RESULTS_DIR)
    for m in data["models"].values():
        lo, hi = wilson(m["run1"], data["questions"])
        assert f"{m['run1']}/{data['questions']}" in rows and f"[{lo:.2f}, {hi:.2f}]" in rows
        assert m["stable"] <= m["run1"] and m["all_runs"] >= m["stable"] * data["runs"]
    assert rows in fields["holdout_rows"] and "/83" not in "".join(fields.values())


def test_holdout_summary_sums_agree():
    """The reported counts must fit each other: questions, repeats, types and the agreement."""
    data = tomllib.loads(build_landing.HOLDOUT.read_text(encoding="utf-8"))
    n, total = data["questions"], data["questions"] * data["runs"]
    review, types = data["codex_review"], data["types_post_hoc"]
    tables = [data["models"], review["execution"], review["execution_and_answer"]]
    assert all(t.keys() == data["models"].keys() for t in [*tables, types, data["requests"]])
    for table in tables:
        for m in table.values():
            assert m["stable"] <= m["run1"] <= n
            assert m["stable"] * data["runs"] <= m["all_runs"] <= total
    for label, m in data["models"].items():
        assert sum(c for c, _ in types[label].values()) == m["run1"]
        assert sum(q for _, q in types[label].values()) == n
        assert review["execution_and_answer"][label]["all_runs"] \
            <= review["execution"][label]["all_runs"]
    a = review["agreement"]
    assert sum(a.values()) == total * len(data["models"])
    assert a["both_pass"] + a["only_grader_passes"] \
        == sum(m["all_runs"] for m in data["models"].values())
    assert a["both_pass"] + a["only_review_passes"] \
        == sum(m["all_runs"] for m in review["execution_and_answer"].values())


def test_stable_count_needs_every_run():
    runs = [("A", True), ("A", True), ("B", True), ("B", False), ("C", None)]
    assert build_landing.stable_count([{"id": i, "correct": c} for i, c in runs]) == (1, 2)


def test_same_day_speed_ignores_other_days_and_ungraded_runs():
    from scripts.build_landing import same_day_speed

    def rec(qid, day, seconds, correct=True):
        return {"id": qid, "run": 1, "time": f"{day}T10:00:00", "seconds": seconds,
                "correct": correct}
    a = [rec("L01", "2026-12-18", 10), rec("L02", "2026-12-18", 20), rec("L03", "2026-12-18", 5),
         rec("L04", "2026-12-18", 1)]
    b = [rec("L01", "2026-12-18", 30), rec("L02", "2026-12-18", 50),
         rec("L03", "2026-12-23", 900),  # another day
         rec("L04", "2026-12-18", 900, correct=None)]  # provider error
    assert same_day_speed(a, b) == (2, 15, 40)
    assert same_day_speed(a, []) == (0, 0.0, 0.0)
