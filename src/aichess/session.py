from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from .config import Color, gemini_color
from .protocol import ParsedTurn

ModelName = Literal["chatgpt", "gemini"]
SessionStatus = Literal["running", "completed", "paused_error", "paused_manual"]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def create_session_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


class ParsedFields(BaseModel):
    move: str
    strategy: str
    assessment: str
    outcome: str


class TurnRecord(BaseModel):
    actor: ModelName
    color: Color
    prompt: str
    raw_response: str
    parsed_fields: ParsedFields
    attempt_count: int = Field(ge=1)
    timestamp: str = Field(default_factory=utc_now_iso)


class SessionState(BaseModel):
    session_id: str
    started_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)
    status: SessionStatus = "running"
    stop_reason: str | None = None
    current_full_move: int = Field(default=0, ge=0)
    side_to_move: Color = "white"
    move_history: list[str] = Field(default_factory=list)
    turns: list[TurnRecord] = Field(default_factory=list)
    latest_outcome_by_model: dict[ModelName, str] = Field(
        default_factory=lambda: {"chatgpt": "ongoing", "gemini": "ongoing"}
    )
    color_by_model: dict[ModelName, Color]


def create_session(chatgpt_color: Color, session_id: str | None = None) -> SessionState:
    return SessionState(
        session_id=session_id or create_session_id(),
        color_by_model={
            "chatgpt": chatgpt_color,
            "gemini": gemini_color(chatgpt_color),
        },
    )


def append_turn(
    session: SessionState,
    *,
    actor: ModelName,
    prompt: str,
    raw_response: str,
    parsed_turn: ParsedTurn,
    attempt_count: int,
) -> None:
    actor_color = session.color_by_model[actor]
    turn = TurnRecord(
        actor=actor,
        color=actor_color,
        prompt=prompt,
        raw_response=raw_response,
        parsed_fields=ParsedFields(
            move=parsed_turn.move,
            strategy=parsed_turn.strategy,
            assessment=parsed_turn.assessment,
            outcome=parsed_turn.outcome,
        ),
        attempt_count=attempt_count,
    )
    session.turns.append(turn)
    session.move_history.append(parsed_turn.move)
    session.latest_outcome_by_model[actor] = parsed_turn.outcome

    if session.side_to_move == "white":
        session.side_to_move = "black"
    else:
        session.side_to_move = "white"
        session.current_full_move += 1
    session.updated_at = utc_now_iso()


def save_session(session: SessionState, path: Path) -> Path:
    destination = path.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(session.model_dump_json(indent=2), encoding="utf-8")
    mini_path = _mini_session_path(destination)
    mini_turns = [_to_mini_turn(turn) for turn in session.turns]
    mini_path.write_text(json.dumps(mini_turns, indent=2), encoding="utf-8")
    return destination


def load_session(path: Path) -> SessionState:
    source = path.resolve()
    return SessionState.model_validate_json(source.read_text(encoding="utf-8"))


def _mini_session_path(session_path: Path) -> Path:
    if session_path.suffix:
        return session_path.with_name(f"{session_path.stem}.mini{session_path.suffix}")
    return session_path.with_name(f"{session_path.name}.mini.json")


def _to_mini_turn(turn: TurnRecord) -> dict[str, str]:
    return {
        "actor": turn.actor,
        "color": turn.color,
        "move": turn.parsed_fields.move,
        "strategy": turn.parsed_fields.strategy,
        "assessment": turn.parsed_fields.assessment,
        "outcome": turn.parsed_fields.outcome,
    }
