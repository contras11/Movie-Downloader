"""cli.py の入力・終了コードテスト"""

import argparse
import signal
from unittest.mock import patch

import pytest

from ytdlpcli.cli import _cmd_run, main
from ytdlpcli.domain.config import AppConfig
from ytdlpcli.exceptions import UrlFileReadError, YtdlpCliError
from ytdlpcli.presentation.cli import (
    _read_urls_from_args,
    _read_urls_interactive,
    build_parser,
)


@pytest.mark.parametrize(
    "arguments",
    [
        ["run", "--workers", "0"],
        ["run", "--format-list-limit", "0"],
        ["run", "--retries", "-1"],
        ["run", "--merge-output-format", "   "],
        ["config", "--set-mode", "invalid"],
        ["config", "--set-audio-format", "invalid"],
    ],
)
def test_invalid_cli_values_exit_with_code_2(arguments):
    with pytest.raises(SystemExit) as exc_info:
        build_parser().parse_args(arguments)

    assert exc_info.value.code == 2


def test_missing_url_file_does_not_fall_back_to_interactive_input(tmp_path):
    args = argparse.Namespace(url=None, url_file=str(tmp_path / "missing.txt"))

    with pytest.raises(UrlFileReadError):
        _read_urls_from_args(args)


def test_invalid_utf8_url_file_is_reported_as_input_error(tmp_path):
    url_file = tmp_path / "urls.txt"
    url_file.write_bytes(b"\xff\xfe")
    args = argparse.Namespace(url=None, url_file=str(url_file))

    with pytest.raises(UrlFileReadError):
        _read_urls_from_args(args)


def test_main_converts_keyboard_interrupt_to_exit_code_130():
    with (
        patch("sys.argv", ["ytdlpcli", "run"]),
        patch("ytdlpcli.cli._cmd_run", side_effect=KeyboardInterrupt),
        pytest.raises(SystemExit) as exc_info,
    ):
        main()

    assert exc_info.value.code == 130


def test_main_converts_expected_cli_error_to_exit_code_2():
    with (
        patch("sys.argv", ["ytdlpcli", "run"]),
        patch("ytdlpcli.cli._cmd_run", side_effect=YtdlpCliError("input error")),
        pytest.raises(SystemExit) as exc_info,
    ):
        main()

    assert exc_info.value.code == 2


def test_interactive_url_input_accepts_eof_after_urls():
    with patch("builtins.input", side_effect=["https://example.com/video", EOFError]):
        assert _read_urls_interactive() == ["https://example.com/video"]


def test_main_reports_eof_at_a_required_prompt_as_input_error():
    with (
        patch("sys.argv", ["ytdlpcli", "run"]),
        patch("ytdlpcli.cli._cmd_run", side_effect=EOFError),
        pytest.raises(SystemExit) as exc_info,
    ):
        main()

    assert exc_info.value.code == 2


def test_interrupt_during_format_selection_stops_before_download():
    args = build_parser().parse_args(["run", "--mode", "ask", "--url", "https://example.com/video"])

    def interrupt_selection(*args):
        signal.raise_signal(signal.SIGINT)
        return []

    with (
        patch("ytdlpcli.cli._load_config_for_cli", return_value=AppConfig(prevent_sleep=False)),
        patch("ytdlpcli.cli.create_jobs", side_effect=interrupt_selection),
        pytest.raises(KeyboardInterrupt),
    ):
        _cmd_run(args)


def test_run_overrides_do_not_change_saved_config(tmp_path, monkeypatch):
    import json

    config = tmp_path / "config.json"
    monkeypatch.setattr("ytdlpcli.cli.DEFAULT_CONFIG_PATH", str(config))
    monkeypatch.setattr("sys.argv", ["ytdlpcli", "config", "--set-workers", "4", "--set-no-prevent-sleep"])
    with pytest.raises(SystemExit) as saved:
        main()
    assert saved.value.code == 0
    original = config.read_bytes()
    assert json.loads(original)["max_workers"] == 4
    assert json.loads(original)["prevent_sleep"] is False

    args = build_parser().parse_args(["run", "--workers", "1", "--mode", "auto", "--url", "video"])
    with patch("ytdlpcli.cli.execute_parallel", return_value=[]) as execute:
        assert _cmd_run(args) == 0
    assert execute.call_args.args[1].max_workers == 1
    assert config.read_bytes() == original
