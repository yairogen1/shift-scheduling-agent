"""Load config.toml and build an OpenAI-compatible client for the chosen model."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.toml"


@dataclass(frozen=True)
class ModelChoice:
    label: str
    provider: str
    model: str
    base_url: str
    api_key_env: str


@dataclass(frozen=True)
class AppConfig:
    today: str
    max_steps: int
    temperature: float
    models: list[ModelChoice]
    # The next shift to start today (morning/evening/night); shifts of today before it
    # already started. None: nothing of today has started yet.
    now_shift: str | None = None

    def model(self, label_or_id: str | None = None) -> ModelChoice:
        if label_or_id is None:
            return self.models[0]
        for m in self.models:
            if label_or_id in (m.label, m.model):
                return m
        raise KeyError(f"model '{label_or_id}' is not in config.toml")


def load_config(path: Path = CONFIG_PATH) -> AppConfig:
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    providers = raw["providers"]
    models = [
        ModelChoice(m["label"], m["provider"], m["model"],
                    providers[m["provider"]]["base_url"], providers[m["provider"]]["api_key_env"])
        for m in raw["models"]
    ]
    app = raw["app"]
    return AppConfig(app["today"], int(app["max_steps"]), float(app["temperature"]), models,
                     app.get("now_shift"))


def get_api_key(choice: ModelChoice) -> str | None:
    """Key from the environment (.env locally, platform Secrets in the live demo)."""
    load_dotenv(ROOT / ".env")
    return os.environ.get(choice.api_key_env) or None


def make_client(choice: ModelChoice) -> OpenAI:
    key = get_api_key(choice)
    if not key:
        raise MissingKeyError(choice.api_key_env)
    # max_retries=0: the agent loop reports rate limits to the user instead of hanging.
    return OpenAI(base_url=choice.base_url, api_key=key, max_retries=0, timeout=60)


class MissingKeyError(RuntimeError):
    def __init__(self, env_name: str):
        super().__init__(f"missing API key: set {env_name} in .env or in the app's Secrets")
        self.env_name = env_name
