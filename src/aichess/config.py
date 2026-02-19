from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import (
    BaseModel,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

Color = Literal["white", "black"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]
BrowserMode = Literal["persistent", "cdp_attach"]


DEFAULT_SYSTEM_RULES = (
    "You are playing a chess game against another model.\n"
    "Use SAN notation for MOVE.\n"
    "Always output the required four fields and nothing else."
)

DEFAULT_TURN_TEMPLATE = (
    "{system_rules}\n\n"
    "MATCH SETUP\n"
    "White: {white_model}\n"
    "Black: {black_model}\n"
    "You are: {your_model} ({your_color})\n"
    "Side to move: {side_to_move}\n"
    "Full-move number in progress: {next_full_move}\n\n"
    "MOVE HISTORY (PGN-like)\n"
    "{move_history}\n\n"
    "REQUIRED OUTPUT FORMAT\n"
    "{required_format}\n\n"
    "{retry_context}"
)


class ConfigError(RuntimeError):
    """Raised when loading or validating config fails."""


class TimeoutsMs(BaseModel):
    input: int = Field(default=15000, ge=1000)
    response: int = Field(default=120000, ge=1000)


class PromptConfig(BaseModel):
    system_rules: str = DEFAULT_SYSTEM_RULES
    turn_template: str = DEFAULT_TURN_TEMPLATE

    @field_validator("system_rules", "turn_template")
    @classmethod
    def _non_empty_text(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("must not be empty")
        return value


class BrowserConfig(BaseModel):
    mode: BrowserMode = "persistent"
    cdp_url: str = "http://127.0.0.1:9222"

    @field_validator("cdp_url")
    @classmethod
    def _clean_cdp_url(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def _validate_browser_config(self) -> "BrowserConfig":
        if self.mode == "cdp_attach" and not self.cdp_url:
            raise ValueError("browser.cdp_url must be set when browser.mode=cdp_attach")
        return self


class AppConfig(BaseModel):
    chatgpt_url: str = "https://chatgpt.com/"
    gemini_url: str = "https://gemini.google.com/app"
    chatgpt_profile_dir: Path = Path("profiles/chatgpt")
    gemini_profile_dir: Path = Path("profiles/gemini")
    chatgpt_color: Color = "white"
    move_limit_full_moves: int = Field(default=50, ge=1)
    move_limit_continue_default_full_moves: int = Field(default=10, ge=1)
    retry_limit_per_turn: int = Field(default=3, ge=0)
    timeouts_ms: TimeoutsMs = Field(default_factory=TimeoutsMs)
    headless: bool = False
    log_level: LogLevel = "INFO"
    browser: BrowserConfig = Field(default_factory=BrowserConfig)
    prompts: PromptConfig = Field(default_factory=PromptConfig)

    @field_validator("chatgpt_url", "gemini_url")
    @classmethod
    def _non_empty_url(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("must not be empty")
        return trimmed

    @field_validator("chatgpt_profile_dir", "gemini_profile_dir", mode="before")
    @classmethod
    def _pathify(cls, value: Path | str) -> Path:
        return Path(value).expanduser()


def gemini_color(chatgpt_color: Color) -> Color:
    return "black" if chatgpt_color == "white" else "white"


def _resolve_path(base_dir: Path, candidate: Path) -> Path:
    if candidate.is_absolute():
        return candidate
    return (base_dir / candidate).resolve()


def load_config(path: Path) -> AppConfig:
    config_path = path.resolve()
    if not config_path.exists():
        raise ConfigError(f"Config file not found: {config_path}")

    try:
        payload = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        config = AppConfig.model_validate(payload)
    except (yaml.YAMLError, ValidationError) as exc:
        raise ConfigError(f"Invalid config at {config_path}: {exc}") from exc

    base_dir = config_path.parent
    config.chatgpt_profile_dir = _resolve_path(base_dir, config.chatgpt_profile_dir)
    config.gemini_profile_dir = _resolve_path(base_dir, config.gemini_profile_dir)
    return config


def config_to_yaml(config: AppConfig | None = None) -> str:
    model = config or AppConfig()
    data = model.model_dump(mode="json")
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=False)


def write_example_config(path: Path, overwrite: bool = False) -> Path:
    destination = path.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and not overwrite:
        raise ConfigError(f"Config already exists: {destination}")

    destination.write_text(config_to_yaml(), encoding="utf-8")
    return destination
