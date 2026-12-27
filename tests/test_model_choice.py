"""The app offers the two compared models, Super first, whatever the weighted score says."""

import tomllib
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import agent.config
from tools.state import SchedulingState
from ui.model_choice import chosen_label, first_with_key, shown_models

APP = str(Path(__file__).resolve().parent.parent / "app.py")
SUPER = "Nemotron 3.5 Super (OpenRouter free)"
GEMINI = "Gemini 3.5 Flash-Lite (Google)"
KEYS = {SUPER: "OPENROUTER_API_KEY", GEMINI: "GEMINI_API_KEY"}


def test_super_is_the_default_and_gemini_the_alternative():
    assert [m.label for m in shown_models()] == [SUPER, GEMINI]
    assert chosen_label() == SUPER


def test_the_historical_models_stay_in_the_config():
    labels = {m.label for m in agent.config.load_config().models}
    assert {"Nemotron 3 Ultra (OpenRouter free)", "Gemini 3.1 Flash-Lite (Google)"} <= labels


def test_a_label_without_an_entry_is_an_error(tmp_path):
    raw = agent.config.CONFIG_PATH.read_text(encoding="utf-8")
    broken = tmp_path / "config.toml"
    broken.write_text(raw.replace(f'shown_models = ["{SUPER}"', 'shown_models = ["No such model"'),
                      encoding="utf-8")
    assert tomllib.loads(broken.read_text(encoding="utf-8"))["app"]["shown_models"][0] != SUPER
    with pytest.raises(KeyError):
        shown_models(broken)


def test_first_with_key():
    assert first_with_key(["a", "b"], {"a": True, "b": True}) == 0
    assert first_with_key(["a", "b"], {"a": False, "b": True}) == 1
    assert first_with_key(["a", "b"], {"a": False, "b": False}) == 0


@pytest.fixture
def start_app(tmp_path, monkeypatch):
    """Run the real app with the given keys only: no .env, no model call, no real data/runtime."""
    resumed = SchedulingState.resume.__func__
    monkeypatch.setattr(SchedulingState, "resume",
                        classmethod(lambda cls, *a, **k: resumed(cls, runtime_dir=tmp_path)))
    monkeypatch.setattr(agent.config, "load_dotenv", lambda *a, **k: False)

    def run(*with_key):
        for label, env in KEYS.items():
            if label in with_key:
                monkeypatch.setenv(env, "test-value")
            else:
                monkeypatch.delenv(env, raising=False)
        at = AppTest.from_file(APP, default_timeout=60).run()
        assert not at.exception
        return at
    return run


@pytest.mark.parametrize(("keys", "selected"), [
    ((SUPER, GEMINI), SUPER), ((SUPER,), SUPER), ((GEMINI,), GEMINI), ((), SUPER)])
def test_the_selected_model_follows_the_keys(start_app, keys, selected):
    at = start_app(*keys)
    box = at.sidebar.selectbox[0]
    assert box.value == selected
    assert box.options == [m if m in keys else f"{m} (אין מפתח)" for m in (SUPER, GEMINI)]
    assert bool(at.sidebar.warning) == (selected not in keys)


def test_the_alternative_can_be_selected(start_app):
    at = start_app(SUPER, GEMINI)
    at.sidebar.selectbox[0].set_value(GEMINI).run()
    assert not at.exception and at.sidebar.selectbox[0].value == GEMINI


def test_a_request_without_a_key_names_the_missing_variable(start_app):
    at = start_app()
    at.chat_input[0].set_value("מי עובד מחר?").run()
    assert not at.exception
    assert any(KEYS[SUPER] in e.value for e in at.error)
