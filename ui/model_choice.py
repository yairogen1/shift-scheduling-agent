"""Which models the app offers and which one is the default: [app] shown_models in config.toml.

Kept apart from agent/config.py, which belongs to the frozen agent. The landing page and the video
read the chosen model from here too, so they cannot disagree with the app. The chosen model is a
decision; it is not computed from the weighted score, and the two may differ.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from agent.config import CONFIG_PATH, ModelChoice, load_config


def shown_models(path: Path = CONFIG_PATH) -> list[ModelChoice]:
    """The models to offer, default first. A label that is not a [[models]] entry is an error."""
    labels = tomllib.loads(path.read_text(encoding="utf-8"))["app"]["shown_models"]
    if not labels:
        raise ValueError("shown_models in config.toml is empty")
    cfg = load_config(path)
    return [cfg.model(label) for label in labels]


def chosen_label(path: Path = CONFIG_PATH) -> str:
    return shown_models(path)[0].label


def first_with_key(labels: list[str], has_key: dict[str, bool]) -> int:
    """Index of the model to select at the start: the first that can answer, else the default."""
    return next((i for i, label in enumerate(labels) if has_key[label]), 0)
