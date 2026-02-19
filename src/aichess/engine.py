from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol

from .adapters.base import AdapterError
from .config import AppConfig
from .protocol import (
    ParsedTurn,
    ProtocolParseError,
    build_retry_context,
    build_turn_prompt,
    parse_model_response,
)
from .session import ModelName, SessionState, append_turn, save_session

LogFn = Callable[[str], None]


class TurnAdapter(Protocol):
    name: str

    def send_prompt_and_get_response(
        self,
        prompt: str,
        input_timeout_ms: int,
        response_timeout_ms: int,
    ) -> str: ...


@dataclass
class EngineResult:
    session: SessionState
    session_path: Path


class MatchEngine:
    def __init__(
        self,
        *,
        config: AppConfig,
        chatgpt_adapter: TurnAdapter,
        gemini_adapter: TurnAdapter,
        session_path: Path,
        log: LogFn | None = None,
    ) -> None:
        self.config = config
        self.adapters: dict[ModelName, TurnAdapter] = {
            "chatgpt": chatgpt_adapter,
            "gemini": gemini_adapter,
        }
        self.session_path = session_path
        self.log = log or (lambda _: None)

    def run(self, session: SessionState) -> EngineResult:
        session.status = "running"
        session.stop_reason = None
        save_session(session, self.session_path)

        while True:
            agreed_outcome = self._agreed_outcome(session)
            if agreed_outcome:
                session.status = "completed"
                session.stop_reason = f"agreed_outcome:{agreed_outcome}"
                save_session(session, self.session_path)
                return EngineResult(session=session, session_path=self.session_path)

            if self._move_limit_reached(session):
                session.status = "completed"
                session.stop_reason = (
                    f"move_limit_reached:{self.config.move_limit_full_moves}"
                )
                save_session(session, self.session_path)
                return EngineResult(session=session, session_path=self.session_path)

            actor = self._actor_for_side(session)
            adapter = self.adapters[actor]
            prompt = self._build_prompt(session, actor, retry_context=None)
            self.log(
                "Turn start: "
                f"actor={actor} side={session.side_to_move} "
                f"full_move={session.current_full_move + 1}"
            )
            parsed, raw_response, attempts = self._execute_turn_with_retries(
                session=session,
                actor=actor,
                adapter=adapter,
                base_prompt=prompt,
            )
            if parsed is None:
                save_session(session, self.session_path)
                return EngineResult(session=session, session_path=self.session_path)

            append_turn(
                session,
                actor=actor,
                prompt=prompt,
                raw_response=raw_response,
                parsed_turn=parsed,
                attempt_count=attempts,
            )
            save_session(session, self.session_path)
            self.log(
                "Turn complete: "
                f"actor={actor} move={parsed.move} outcome={parsed.outcome}"
            )

    def _move_limit_reached(self, session: SessionState) -> bool:
        return session.current_full_move >= self.config.move_limit_full_moves

    @staticmethod
    def _agreed_outcome(session: SessionState) -> str | None:
        chatgpt_outcome = session.latest_outcome_by_model.get("chatgpt", "ongoing")
        gemini_outcome = session.latest_outcome_by_model.get("gemini", "ongoing")
        if chatgpt_outcome != "ongoing" and chatgpt_outcome == gemini_outcome:
            return chatgpt_outcome
        return None

    @staticmethod
    def _display_name(model_name: ModelName) -> str:
        return "ChatGPT" if model_name == "chatgpt" else "Gemini"

    def _actor_for_side(self, session: SessionState) -> ModelName:
        for model_name, color in session.color_by_model.items():
            if color == session.side_to_move:
                return model_name
        raise RuntimeError(
            f"No actor mapped for side '{session.side_to_move}' in {session.color_by_model}"
        )

    def _build_prompt(
        self,
        session: SessionState,
        actor: ModelName,
        retry_context: str | None,
    ) -> str:
        white_model = next(
            model for model, color in session.color_by_model.items() if color == "white"
        )
        black_model = next(
            model for model, color in session.color_by_model.items() if color == "black"
        )
        return build_turn_prompt(
            template=self.config.prompts.turn_template,
            system_rules=self.config.prompts.system_rules,
            white_model=self._display_name(white_model),
            black_model=self._display_name(black_model),
            your_model=self._display_name(actor),
            your_color=session.color_by_model[actor],
            side_to_move=session.side_to_move,
            next_full_move=session.current_full_move + 1,
            move_history=session.move_history,
            retry_context=retry_context,
        )

    def _execute_turn_with_retries(
        self,
        *,
        session: SessionState,
        actor: ModelName,
        adapter: TurnAdapter,
        base_prompt: str,
    ) -> tuple[ParsedTurn | None, str, int]:
        max_attempts = self.config.retry_limit_per_turn + 1
        current_prompt = base_prompt
        latest_raw_response = ""

        for attempt in range(1, max_attempts + 1):
            latest_raw_response = ""
            try:
                latest_raw_response = adapter.send_prompt_and_get_response(
                    prompt=current_prompt,
                    input_timeout_ms=self.config.timeouts_ms.input,
                    response_timeout_ms=self.config.timeouts_ms.response,
                )
                parsed = parse_model_response(latest_raw_response)
                return parsed, latest_raw_response, attempt
            except (AdapterError, ProtocolParseError) as exc:
                error_text = str(exc)
                self.log(
                    f"Turn retry: actor={actor} attempt={attempt}/{max_attempts} error={error_text}"
                )
                if attempt >= max_attempts:
                    session.status = "paused_error"
                    session.stop_reason = (
                        f"{actor}_turn_failed_after_{max_attempts}_attempts: {error_text}"
                    )
                    return None, latest_raw_response, attempt

                retry_context = build_retry_context(
                    raw_response=latest_raw_response,
                    error_message=error_text,
                )
                current_prompt = self._build_prompt(session, actor, retry_context)

        session.status = "paused_error"
        session.stop_reason = f"{actor}_turn_failed"
        return None, latest_raw_response, max_attempts
