from pathlib import Path

from aichess.config import AppConfig, ConfigError, load_config, write_example_config


def test_write_example_config_and_load(tmp_path: Path) -> None:
    config_path = tmp_path / "config.yaml"
    write_example_config(config_path)
    config = load_config(config_path)
    assert isinstance(config, AppConfig)
    assert config.chatgpt_profile_dir.is_absolute()
    assert config.gemini_profile_dir.is_absolute()
    assert config.move_limit_continue_default_full_moves >= 1


def test_load_config_invalid_color(tmp_path: Path) -> None:
    config_path = tmp_path / "bad.yaml"
    config_path.write_text(
        (
            "chatgpt_url: https://chatgpt.com/\n"
            "gemini_url: https://gemini.google.com/app\n"
            "chatgpt_profile_dir: profiles/chatgpt\n"
            "gemini_profile_dir: profiles/gemini\n"
            "chatgpt_color: green\n"
        ),
        encoding="utf-8",
    )
    try:
        load_config(config_path)
        assert False, "Expected ConfigError"
    except ConfigError:
        assert True


def test_load_config_cdp_attach_mode(tmp_path: Path) -> None:
    config_path = tmp_path / "cdp.yaml"
    config_path.write_text(
        (
            "browser:\n"
            "  mode: cdp_attach\n"
            "  cdp_url: http://127.0.0.1:9222\n"
        ),
        encoding="utf-8",
    )
    config = load_config(config_path)
    assert config.browser.mode == "cdp_attach"
    assert config.browser.cdp_url == "http://127.0.0.1:9222"


def test_load_config_cdp_attach_requires_url(tmp_path: Path) -> None:
    config_path = tmp_path / "bad-cdp.yaml"
    config_path.write_text(
        (
            "browser:\n"
            "  mode: cdp_attach\n"
            "  cdp_url: \"   \"\n"
        ),
        encoding="utf-8",
    )
    try:
        load_config(config_path)
        assert False, "Expected ConfigError"
    except ConfigError:
        assert True
