from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console

from .adapters import AdapterError, ChatGPTWebAdapter, GeminiWebAdapter
from .browser import BrowserManager, BrowserStartError
from .config import AppConfig, ConfigError, load_config, write_example_config
from .engine import MatchEngine
from .session import create_session, load_session, save_session

app = typer.Typer(add_completion=False, help="Relay chess turns between ChatGPT and Gemini.")
console = Console()


def _load_config_or_exit(path: Path) -> AppConfig:
    try:
        return load_config(path)
    except ConfigError as exc:
        console.print(f"[red]Config error:[/red] {exc}")
        raise typer.Exit(code=1) from exc


def _sessions_dir(config_path: Path) -> Path:
    return config_path.resolve().parent / "sessions"


def _logs_dir(config_path: Path) -> Path:
    return config_path.resolve().parent / "logs"


def _ensure_runtime_dirs(config_path: Path, config: AppConfig) -> None:
    config.chatgpt_profile_dir.mkdir(parents=True, exist_ok=True)
    config.gemini_profile_dir.mkdir(parents=True, exist_ok=True)
    _sessions_dir(config_path).mkdir(parents=True, exist_ok=True)
    _logs_dir(config_path).mkdir(parents=True, exist_ok=True)


def _run_match(config: AppConfig, session_path: Path, *, session=None) -> None:
    state = session or create_session(config.chatgpt_color)
    manager = BrowserManager(config)
    try:
        try:
            bundle = manager.start()
        except BrowserStartError as exc:
            console.print(f"[red]Browser startup failed:[/red] {exc}")
            raise typer.Exit(code=1) from exc
        chatgpt_adapter = ChatGPTWebAdapter(bundle.chatgpt_page)
        gemini_adapter = GeminiWebAdapter(bundle.gemini_page)

        try:
            chatgpt_adapter.check_ready(config.timeouts_ms.input)
            gemini_adapter.check_ready(config.timeouts_ms.input)
        except AdapterError as exc:
            console.print("[red]Adapter not ready:[/red] unable to find an input area.")
            console.print(f"Details: {exc}")
            if config.browser.mode == "cdp_attach":
                console.print(
                    "Verify Chrome is running with remote debugging and both sites are signed in."
                )
            else:
                console.print(
                    "Run `aichess check --config config.yaml` and complete login in both windows."
                )
            raise typer.Exit(code=1) from exc

        engine = MatchEngine(
            config=config,
            chatgpt_adapter=chatgpt_adapter,
            gemini_adapter=gemini_adapter,
            session_path=session_path,
            log=lambda line: console.print(f"[dim]{line}[/dim]"),
        )
        while True:
            result = engine.run(state)
            console.print(
                "[green]Match ended.[/green] "
                f"status={result.session.status} reason={result.session.stop_reason}"
            )
            console.print(f"Session file: {result.session_path}")

            if not _did_hit_move_limit(result.session.stop_reason):
                break

            should_continue = typer.confirm(
                "Move limit reached. Continue this match?",
                default=False,
            )
            if not should_continue:
                break

            extension = typer.prompt(
                "Additional full moves to add",
                type=int,
                default=config.move_limit_continue_default_full_moves,
            )
            if extension <= 0:
                console.print("[yellow]Invalid extension. Ending run.[/yellow]")
                break

            config.move_limit_full_moves += extension
            console.print(
                "[cyan]Continuing match.[/cyan] "
                f"New move limit: {config.move_limit_full_moves}"
            )
    except KeyboardInterrupt:
        state.status = "paused_manual"
        state.stop_reason = "manual_interrupt"
        save_session(state, session_path)
        console.print("[yellow]Paused manually. Session saved.[/yellow]")
        console.print(f"Session file: {session_path}")
    finally:
        manager.stop()


def _did_hit_move_limit(stop_reason: str | None) -> bool:
    return bool(stop_reason and stop_reason.startswith("move_limit_reached:"))


def _safe_page_url(adapter: ChatGPTWebAdapter | GeminiWebAdapter) -> str:
    try:
        return adapter.page.url
    except Exception:
        return "<unavailable>"


def _is_probable_auth_url(url: str) -> bool:
    lowered = url.lower()
    indicators = (
        "accounts.google.com",
        "auth.openai.com",
        "login",
        "signin",
    )
    return any(token in lowered for token in indicators)


def _check_adapter_ready(
    adapter: ChatGPTWebAdapter | GeminiWebAdapter, timeout_ms: int
) -> tuple[bool, str]:
    try:
        adapter.check_ready(timeout_ms)
        return True, ""
    except AdapterError as exc:
        return False, str(exc)


@app.command()
def init(
    config: Path = typer.Option(Path("config.yaml"), "--config", help="Config file path."),
    force: bool = typer.Option(False, "--force", help="Overwrite existing config file."),
) -> None:
    config_path = config.resolve()
    profiles_dir = config_path.parent / "profiles"
    (profiles_dir / "chatgpt").mkdir(parents=True, exist_ok=True)
    (profiles_dir / "gemini").mkdir(parents=True, exist_ok=True)
    (config_path.parent / "sessions").mkdir(parents=True, exist_ok=True)
    (config_path.parent / "logs").mkdir(parents=True, exist_ok=True)

    try:
        write_example_config(config_path, overwrite=force)
        console.print(f"[green]Wrote config:[/green] {config_path}")
    except ConfigError as exc:
        if "already exists" in str(exc):
            console.print(f"[yellow]Config unchanged:[/yellow] {config_path}")
        else:
            raise

    console.print("Created runtime directories.")
    console.print("Next: install Playwright Chromium with `playwright install chromium`.")


@app.command()
def check(
    config: Path = typer.Option(Path("config.yaml"), "--config", help="Config file path."),
) -> None:
    config_path = config.resolve()
    app_config = _load_config_or_exit(config_path)
    _ensure_runtime_dirs(config_path, app_config)

    manager = BrowserManager(app_config)
    try:
        try:
            bundle = manager.start()
        except BrowserStartError as exc:
            console.print(f"[red]Browser startup failed:[/red] {exc}")
            if app_config.browser.mode == "cdp_attach":
                console.print(
                    "On Windows, start Chrome like:\n"
                    "`& \"C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe\" "
                    "--remote-debugging-port=9222`"
                )
            raise typer.Exit(code=1) from exc
        chatgpt_adapter = ChatGPTWebAdapter(bundle.chatgpt_page)
        gemini_adapter = GeminiWebAdapter(bundle.gemini_page)

        if app_config.browser.mode == "cdp_attach":
            console.print(
                "CDP attach mode active. Complete login in your Chrome tabs if needed, then return."
            )
        else:
            console.print("Browser windows opened. Complete login if needed, then return here.")
        while True:
            chatgpt_ready, chatgpt_error = _check_adapter_ready(
                chatgpt_adapter, app_config.timeouts_ms.input
            )
            gemini_ready, gemini_error = _check_adapter_ready(
                gemini_adapter, app_config.timeouts_ms.input
            )

            if chatgpt_ready and gemini_ready:
                console.print(
                    "[green]Adapters look ready.[/green] Both input areas were detected."
                )
                return

            if not chatgpt_ready:
                chatgpt_url = _safe_page_url(chatgpt_adapter)
                console.print(f"[yellow]ChatGPT not ready:[/yellow] {chatgpt_error}")
                console.print(f"ChatGPT page URL: {chatgpt_url}")
                if _is_probable_auth_url(chatgpt_url):
                    console.print("ChatGPT appears to be in an authentication flow.")

            if not gemini_ready:
                gemini_url = _safe_page_url(gemini_adapter)
                console.print(f"[yellow]Gemini not ready:[/yellow] {gemini_error}")
                console.print(f"Gemini page URL: {gemini_url}")
                if _is_probable_auth_url(gemini_url):
                    console.print("Gemini appears to be in an authentication flow.")

            answer = typer.prompt(
                "Press Enter to retry readiness check after login, or type 'q' to quit",
                default="",
                show_default=False,
            ).strip()
            if answer.lower() in {"q", "quit", "exit"}:
                raise typer.Exit(code=1)
    finally:
        manager.stop()


@app.command()
def run(
    config: Path = typer.Option(Path("config.yaml"), "--config", help="Config file path."),
) -> None:
    config_path = config.resolve()
    app_config = _load_config_or_exit(config_path)
    _ensure_runtime_dirs(config_path, app_config)

    session = create_session(app_config.chatgpt_color)
    session_path = _sessions_dir(config_path) / f"{session.session_id}.json"
    save_session(session, session_path)
    console.print(f"Session started: {session.session_id}")
    _run_match(app_config, session_path, session=session)


@app.command()
def resume(
    session: Path = typer.Option(..., "--session", help="Path to saved session JSON."),
    config: Path = typer.Option(Path("config.yaml"), "--config", help="Config file path."),
) -> None:
    config_path = config.resolve()
    app_config = _load_config_or_exit(config_path)
    _ensure_runtime_dirs(config_path, app_config)

    session_path = session.resolve()
    state = load_session(session_path)
    state.status = "running"
    state.stop_reason = None
    save_session(state, session_path)
    console.print(f"Resuming session: {state.session_id}")
    _run_match(app_config, session_path, session=state)


if __name__ == "__main__":
    app()
