from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

ASSESSMENTS = {"winning", "losing", "equal", "unclear"}
OUTCOMES = {"ongoing", "white_win", "black_win", "draw"}
REQUIRED_KEYS = ("MOVE", "STRATEGY", "ASSESSMENT", "OUTCOME")

_FIELD_RE = re.compile(r"^\s*([A-Z_]+)\s*:\s*(.+?)\s*$")
_MOVE_TOKEN_RE = re.compile(r"^\S+$")


class ProtocolParseError(ValueError):
    """Raised when a model response does not match the strict format."""


@dataclass(frozen=True)
class ParsedTurn:
    move: str
    strategy: str
    assessment: str
    outcome: str


def required_format_block() -> str:
    return (
        "MOVE: <SAN move token>\n"
        "STRATEGY: <one short sentence>\n"
        "ASSESSMENT: <winning|losing|equal|unclear>\n"
        "OUTCOME: <ongoing|white_win|black_win|draw>"
    )


def parse_model_response(raw_response: str) -> ParsedTurn:
    fields: dict[str, str] = {}
    for line in raw_response.splitlines():
        match = _FIELD_RE.match(line)
        if not match:
            continue
        key, value = match.group(1), match.group(2)
        if key not in fields:
            fields[key] = value.strip()

    missing = [key for key in REQUIRED_KEYS if key not in fields]
    if missing:
        raise ProtocolParseError(f"Missing required field(s): {', '.join(missing)}")

    move = fields["MOVE"].strip()
    if not move or not _MOVE_TOKEN_RE.match(move):
        raise ProtocolParseError("MOVE must be a single SAN token without spaces")

    strategy = fields["STRATEGY"].strip()
    if not strategy:
        raise ProtocolParseError("STRATEGY must not be empty")

    assessment = fields["ASSESSMENT"].strip().lower()
    if assessment not in ASSESSMENTS:
        allowed = "|".join(sorted(ASSESSMENTS))
        raise ProtocolParseError(f"ASSESSMENT must be one of: {allowed}")

    outcome = fields["OUTCOME"].strip().lower()
    if outcome not in OUTCOMES:
        allowed = "|".join(sorted(OUTCOMES))
        raise ProtocolParseError(f"OUTCOME must be one of: {allowed}")

    return ParsedTurn(
        move=move,
        strategy=strategy,
        assessment=assessment,
        outcome=outcome,
    )


def format_move_history(moves: Iterable[str]) -> str:
    move_list = list(moves)
    if not move_list:
        return "(start position)"

    parts: list[str] = []
    for index in range(0, len(move_list), 2):
        move_number = (index // 2) + 1
        white_move = move_list[index]
        black_move = move_list[index + 1] if index + 1 < len(move_list) else ""
        if black_move:
            parts.append(f"{move_number}. {white_move} {black_move}")
        else:
            parts.append(f"{move_number}. {white_move}")
    return " ".join(parts)


def build_retry_context(raw_response: str, error_message: str) -> str:
    prior = raw_response.strip() or "<no response captured>"
    return (
        "CORRECTION REQUIRED\n"
        "Your previous reply could not be parsed.\n"
        f"Parse error: {error_message}\n"
        "Previous reply:\n"
        f"{prior}\n"
        "Return only the required four fields, in order."
    )


def build_turn_prompt(
    *,
    template: str,
    system_rules: str,
    white_model: str,
    black_model: str,
    your_model: str,
    your_color: str,
    side_to_move: str,
    next_full_move: int,
    move_history: list[str],
    retry_context: str | None = None,
) -> str:
    move_history_text = format_move_history(move_history)
    retry_context_text = retry_context or "No correction needed."
    required_format = required_format_block()
    try:
        return template.format(
            system_rules=system_rules,
            white_model=white_model,
            black_model=black_model,
            your_model=your_model,
            your_color=your_color,
            side_to_move=side_to_move,
            next_full_move=next_full_move,
            move_history=move_history_text,
            required_format=required_format,
            retry_context=retry_context_text,
        )
    except KeyError as exc:
        missing_key = exc.args[0]
        raise ProtocolParseError(
            f"Prompt template is missing required placeholder: {missing_key}"
        ) from exc
