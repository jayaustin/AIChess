from pathlib import Path

from aichess.adapters.base import AdapterError
from aichess.config import AppConfig
from aichess.engine import MatchEngine
from aichess.protocol import ParsedTurn
from aichess.session import append_turn, create_session


def _response(
    move: str,
    *,
    strategy: str = "Develop pieces.",
    assessment: str = "equal",
    outcome: str = "ongoing",
) -> str:
    return (
        f"MOVE: {move}\n"
        f"STRATEGY: {strategy}\n"
        f"ASSESSMENT: {assessment}\n"
        f"OUTCOME: {outcome}\n"
    )


class FakeAdapter:
    def __init__(self, name: str, responses: list[object]) -> None:
        self.name = name
        self.responses = list(responses)
        self.prompts: list[str] = []

    def send_prompt_and_get_response(
        self,
        prompt: str,
        input_timeout_ms: int,
        response_timeout_ms: int,
    ) -> str:
        _ = (input_timeout_ms, response_timeout_ms)
        self.prompts.append(prompt)
        if not self.responses:
            raise AdapterError(f"{self.name} has no queued responses")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return str(item)


def _config(tmp_path: Path, move_limit: int = 2, retries: int = 1) -> AppConfig:
    return AppConfig(
        chatgpt_profile_dir=tmp_path / "profiles" / "chatgpt",
        gemini_profile_dir=tmp_path / "profiles" / "gemini",
        move_limit_full_moves=move_limit,
        retry_limit_per_turn=retries,
    )


def test_engine_stops_at_move_limit(tmp_path: Path) -> None:
    config = _config(tmp_path, move_limit=2, retries=1)
    session = create_session("white", session_id="move-limit")
    session_path = tmp_path / "sessions" / "move-limit.json"

    chatgpt = FakeAdapter("chatgpt", [_response("e4"), _response("Nf3")])
    gemini = FakeAdapter("gemini", [_response("e5"), _response("Nc6")])
    engine = MatchEngine(
        config=config,
        chatgpt_adapter=chatgpt,
        gemini_adapter=gemini,
        session_path=session_path,
    )

    result = engine.run(session)
    assert result.session.status == "completed"
    assert result.session.stop_reason == "move_limit_reached:2"
    assert result.session.current_full_move == 2
    assert len(result.session.turns) == 4


def test_engine_stops_on_agreed_outcome(tmp_path: Path) -> None:
    config = _config(tmp_path, move_limit=10, retries=1)
    session = create_session("white", session_id="agreed")
    session_path = tmp_path / "sessions" / "agreed.json"

    chatgpt = FakeAdapter("chatgpt", [_response("e4", outcome="draw")])
    gemini = FakeAdapter("gemini", [_response("e5", outcome="draw")])
    engine = MatchEngine(
        config=config,
        chatgpt_adapter=chatgpt,
        gemini_adapter=gemini,
        session_path=session_path,
    )

    result = engine.run(session)
    assert result.session.status == "completed"
    assert result.session.stop_reason == "agreed_outcome:draw"
    assert len(result.session.turns) == 2


def test_engine_retries_then_halts_on_parse_failure(tmp_path: Path) -> None:
    config = _config(tmp_path, move_limit=1, retries=1)
    session = create_session("white", session_id="retry-fail")
    session_path = tmp_path / "sessions" / "retry-fail.json"

    chatgpt = FakeAdapter("chatgpt", ["hello", "still invalid"])
    gemini = FakeAdapter("gemini", [])
    engine = MatchEngine(
        config=config,
        chatgpt_adapter=chatgpt,
        gemini_adapter=gemini,
        session_path=session_path,
    )

    result = engine.run(session)
    assert result.session.status == "paused_error"
    assert "chatgpt_turn_failed_after_2_attempts" in (result.session.stop_reason or "")
    assert len(result.session.turns) == 0


def test_engine_parse_failure_recovery(tmp_path: Path) -> None:
    config = _config(tmp_path, move_limit=1, retries=2)
    session = create_session("white", session_id="retry-recover")
    session_path = tmp_path / "sessions" / "retry-recover.json"

    chatgpt = FakeAdapter("chatgpt", ["bad output", _response("e4")])
    gemini = FakeAdapter("gemini", [_response("e5")])
    engine = MatchEngine(
        config=config,
        chatgpt_adapter=chatgpt,
        gemini_adapter=gemini,
        session_path=session_path,
    )

    result = engine.run(session)
    assert result.session.status == "completed"
    assert result.session.stop_reason == "move_limit_reached:1"
    assert len(chatgpt.prompts) == 2
    assert "CORRECTION REQUIRED" in chatgpt.prompts[1]
    assert len(result.session.turns) == 2


def test_engine_resume_from_saved_progress(tmp_path: Path) -> None:
    config = _config(tmp_path, move_limit=1, retries=1)
    session = create_session("white", session_id="resume")
    append_turn(
        session,
        actor="chatgpt",
        prompt="seed prompt",
        raw_response=_response("e4"),
        parsed_turn=ParsedTurn(
            move="e4",
            strategy="Develop pieces.",
            assessment="equal",
            outcome="ongoing",
        ),
        attempt_count=1,
    )
    session_path = tmp_path / "sessions" / "resume.json"

    chatgpt = FakeAdapter("chatgpt", [])
    gemini = FakeAdapter("gemini", [_response("e5")])
    engine = MatchEngine(
        config=config,
        chatgpt_adapter=chatgpt,
        gemini_adapter=gemini,
        session_path=session_path,
    )

    result = engine.run(session)
    assert result.session.status == "completed"
    assert result.session.stop_reason == "move_limit_reached:1"
    assert result.session.current_full_move == 1
    assert len(result.session.turns) == 2
