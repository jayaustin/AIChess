from aichess.protocol import (
    ProtocolParseError,
    build_retry_context,
    build_turn_prompt,
    format_move_history,
    parse_model_response,
)


def test_parse_model_response_success() -> None:
    raw = (
        "MOVE: e4\n"
        "STRATEGY: Control the center.\n"
        "ASSESSMENT: equal\n"
        "OUTCOME: ongoing\n"
    )
    parsed = parse_model_response(raw)
    assert parsed.move == "e4"
    assert parsed.strategy == "Control the center."
    assert parsed.assessment == "equal"
    assert parsed.outcome == "ongoing"


def test_parse_model_response_missing_field() -> None:
    raw = (
        "MOVE: e4\n"
        "STRATEGY: Control the center.\n"
        "ASSESSMENT: equal\n"
    )
    try:
        parse_model_response(raw)
        assert False, "Expected ProtocolParseError"
    except ProtocolParseError as exc:
        assert "OUTCOME" in str(exc)


def test_parse_model_response_invalid_outcome() -> None:
    raw = (
        "MOVE: e4\n"
        "STRATEGY: Control the center.\n"
        "ASSESSMENT: equal\n"
        "OUTCOME: victory\n"
    )
    try:
        parse_model_response(raw)
        assert False, "Expected ProtocolParseError"
    except ProtocolParseError as exc:
        assert "OUTCOME" in str(exc)


def test_format_move_history() -> None:
    assert format_move_history([]) == "(start position)"
    assert format_move_history(["e4", "e5", "Nf3"]) == "1. e4 e5 2. Nf3"


def test_build_turn_prompt_contains_retry_context() -> None:
    retry = build_retry_context("bad output", "missing MOVE")
    prompt = build_turn_prompt(
        template=(
            "{system_rules}\n{white_model}\n{black_model}\n{your_model}\n"
            "{your_color}\n{side_to_move}\n{next_full_move}\n"
            "{move_history}\n{required_format}\n{retry_context}"
        ),
        system_rules="rules",
        white_model="ChatGPT",
        black_model="Gemini",
        your_model="ChatGPT",
        your_color="white",
        side_to_move="white",
        next_full_move=1,
        move_history=["e4"],
        retry_context=retry,
    )
    assert "CORRECTION REQUIRED" in prompt
    assert "1. e4" in prompt
