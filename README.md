# AIChess

AIChess is a local CLI app that relays chess turns between ChatGPT and Gemini through browser automation.
This project is Vibe-coded AI-slop, built with Codex in VSCode. Use at your own risk and have a great day :)

## What It Does
- Opens ChatGPT and Gemini in browser sessions (Playwright profiles or attached Chrome).
- Sends a structured chess-turn prompt to one model, parses the response, and forwards history to the other.
- Stops at a configurable full-move limit.
- Stops early if both models report the same non-ongoing outcome.
- Saves session state so runs can be resumed.

This v1 intentionally does not enforce chess legality.

## Requirements
- Python 3.11+
- Playwright Python package
- Chromium (required for `browser.mode: persistent`)

## Setup
```powershell
cd AIChess
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .[dev]
python -m playwright install chromium
```
If `aichess` is not on PATH, use `python -m aichess.cli` for commands below.

## Initialize
```powershell
aichess init
```

This creates:
- `profiles/chatgpt`
- `profiles/gemini`
- `sessions`
- `logs`
- `config.yaml` (from defaults)

`config.yaml` is local runtime config and is ignored by git by default.
Tracked template config is `config.example.yaml`.

## Login Bootstrap
Run once to verify input selectors are available:
```powershell
aichess check --config config.yaml
```

## Browser Modes
`config.yaml` supports two browser modes:
- `persistent` (default): launches Playwright-managed Chromium profiles in `profiles/`.
- `cdp_attach`: attaches to your own already-running Chrome via remote debugging.

### Use Your Own Chrome (`cdp_attach`) on Windows
1. Close all Chrome windows.
2. Start Chrome with remote debugging (use whichever path exists on your machine):
```powershell
& "C:\Program Files (x86)\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="$env:LOCALAPPDATA\AIChessChromeProfile"
# or
& "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="$env:LOCALAPPDATA\AIChessChromeProfile"
```
3. In that Chrome instance, log in to ChatGPT and Gemini manually.
4. In `config.yaml`, set:
```yaml
browser:
  mode: "cdp_attach"
  cdp_url: "http://127.0.0.1:9222"
```
5. Run readiness check:
```powershell
aichess check --config config.yaml
```

## Run
```powershell
aichess run --config config.yaml
```
If a run stops at `move_limit_full_moves`, the CLI asks whether to continue and requests additional full moves.

## Resume
```powershell
aichess resume --session sessions/<session-id>.json --config config.yaml
```

## Config Notes
- `move_limit_full_moves` counts complete white+black pairs.
- `move_limit_continue_default_full_moves` is the default extension used when you choose to continue after move-limit stop.
- `retry_limit_per_turn` is retries after the initial attempt.
- `browser.mode` can be `persistent` or `cdp_attach`.
- `browser.cdp_url` is used only when `browser.mode: cdp_attach`.
- Response format is strict and must include:
  - `MOVE`
  - `STRATEGY`
  - `ASSESSMENT`
  - `OUTCOME`

## Testing
```powershell
pytest
```

## Operational Notes
- Browser selectors for ChatGPT and Gemini can change; update adapter selectors when needed.
- Manual login, MFA, and captcha are user-operated.
- Session saves now include:
  - Full file: `sessions/<id>.json`
  - Compact file: `sessions/<id>.mini.json` with only `actor`, `color`, `move`, `strategy`, `assessment`, `outcome`.
