from string import Template

from eval.report import load_results
from scripts import build_landing


def test_overlap():
    assert build_landing.overlap((0.85, 0.98), (0.87, 0.99))
    assert not build_landing.overlap((0.5, 0.6), (0.7, 0.9))


def test_comparison_svg_marks_chosen_model():
    models = [
        {"label": "A (free)", "short": "A", "c": 50, "n": 53, "lo": 0.85, "hi": 0.98},
        {"label": "B (free)", "short": "B", "c": 51, "n": 53, "lo": 0.87, "hi": 0.99},
    ]
    svg = build_landing.comparison_svg(models, chosen="B (free)")
    assert svg.startswith("<svg") and svg.endswith("</svg>")
    assert "B (chosen)" in svg and "A (chosen)" not in svg
    assert "50/53" in svg and "51/53" in svg


def test_template_fields_match(tmp_path, monkeypatch):
    """Every $field in the template is filled, and the page shows the measured numbers."""
    monkeypatch.setattr(build_landing, "ASSETS", tmp_path)
    fields = build_landing.build()
    page = Template(build_landing.TEMPLATE.read_text(encoding="utf-8")).substitute(fields)
    assert "$" not in page
    for label, recs in load_results().items():
        graded = [r for r in recs if r["correct"] is not None]
        c = sum(r["correct"] for r in graded)
        assert f"{c}/{len(graded)}" in page, label
    assert "nerfies.github.io" in page  # template credit (CC BY-SA)
