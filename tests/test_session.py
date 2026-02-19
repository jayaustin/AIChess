import json
from pathlib import Path

from aichess.protocol import ParsedTurn
from aichess.session import append_turn, create_session, save_session


def test_save_session_writes_mini_file(tmp_path: Path) -> None:
    session = create_session("white", session_id="mini-output")
    append_turn(
        session,
        actor="chatgpt",
        prompt="prompt",
        raw_response=(
            "MOVE: e4\n"
            "STRATEGY: Control center.\n"
            "ASSESSMENT: equal\n"
            "OUTCOME: ongoing\n"
        ),
        parsed_turn=ParsedTurn(
            move="e4",
            strategy="Control center.",
            assessment="equal",
            outcome="ongoing",
        ),
        attempt_count=1,
    )

    session_path = tmp_path / "sessions" / "mini-output.json"
    save_session(session, session_path)

    mini_path = tmp_path / "sessions" / "mini-output.mini.json"
    assert mini_path.exists()
    payload = json.loads(mini_path.read_text(encoding="utf-8"))
    assert payload == [
        {
            "actor": "chatgpt",
            "color": "white",
            "move": "e4",
            "strategy": "Control center.",
            "assessment": "equal",
            "outcome": "ongoing",
        }
    ]
