"""
formats.py のテスト
"""

import subprocess
import sys
from unittest.mock import MagicMock, patch

import pytest

from ytdlpcli.domain.formats import VideoFormat
from ytdlpcli.exceptions import FormatFetchError, YtdlpNotFoundError
from ytdlpcli.infrastructure.formats import fetch_info_json
from ytdlpcli.presentation.ui import Formatter


@pytest.fixture
def mock_process():
    process = MagicMock(returncode=0)
    process.__enter__.return_value = process
    process.communicate.return_value = ('{"formats": []}', "")
    return process


def test_fetch_info_json_raises_error_when_ytdlp_not_found():
    """yt-dlpが見つからない場合にYtdlpNotFoundErrorを発生させる"""
    with patch("subprocess.Popen") as mock_run:
        mock_run.side_effect = FileNotFoundError("yt-dlp not found")

        with pytest.raises(YtdlpNotFoundError):
            fetch_info_json("https://example.com/video")


def test_fetch_info_json_raises_error_when_command_fails(mock_process):
    """yt-dlpコマンドが失敗した場合にFormatFetchErrorを発生させる"""
    mock_process.returncode = 1
    mock_process.communicate.return_value = ("", "Error: Video not found")

    with patch("subprocess.Popen", return_value=mock_process), pytest.raises(FormatFetchError):
        fetch_info_json("https://example.com/video")


def test_fetch_info_json_raises_error_when_command_times_out(mock_process):
    """フォーマット取得がタイムアウトした場合にFormatFetchErrorへ変換する"""
    mock_process.communicate.side_effect = [subprocess.TimeoutExpired("yt-dlp", 60), ("", "")]
    with (
        patch("subprocess.Popen", return_value=mock_process),
        patch("ytdlpcli.infrastructure.formats.os.killpg"),
        pytest.raises(FormatFetchError, match="タイムアウト"),
    ):
        fetch_info_json("https://example.com/video")


def test_fetch_info_json_raises_error_for_invalid_json(mock_process):
    """yt-dlpのJSONが壊れている場合にFormatFetchErrorへ変換する"""
    mock_process.communicate.return_value = ("not-json", "")

    with patch("subprocess.Popen", return_value=mock_process), pytest.raises(FormatFetchError, match="解析"):
        fetch_info_json("https://example.com/video")


def test_video_format_label():
    """映像形式のラベルが正しくフォーマットされる"""
    fmt = VideoFormat(
        format_id="137",
        ext="mp4",
        width=1920,
        height=1080,
        fps=30.0,
        vcodec="avc1",
        tbr=2500.0,
        filesize=1024 * 1024 * 100,  # 100 MiB
    )

    label = Formatter.video_label(fmt)
    assert "1920x1080" in label
    assert "30fps" in label
    assert "mp4" in label
    assert "avc1" in label
    assert "2500kbps" in label
    assert "100MiB" in label


def test_format_fetch_treats_option_like_url_as_positional_argument(mock_process):
    with patch("subprocess.Popen", return_value=mock_process) as run:
        fetch_info_json("--exec=unexpected-command")

    assert run.call_args.args[0][-2:] == ["--", "--exec=unexpected-command"]


def test_invalid_bytes_in_fetch_error_are_reported_without_decode_failure():
    run_process = subprocess.Popen

    def emit_invalid_error(command, **kwargs):
        return run_process(
            [sys.executable, "-c", "import os; os.write(2, b'error: \\xff'); raise SystemExit(1)"],
            **kwargs,
        )

    with (
        patch("ytdlpcli.infrastructure.formats.subprocess.Popen", side_effect=emit_invalid_error),
        pytest.raises(FormatFetchError, match="error:"),
    ):
        fetch_info_json("https://example.com/video")


def test_fetch_timeout_stops_child_that_keeps_output_open(tmp_path, monkeypatch):
    """親が先に終了しても、パイプを保持した子をタイムアウト時に停止する。"""
    import os
    import signal
    import threading

    child_pid_path = tmp_path / "child.pid"
    script = (
        "import os, time; from pathlib import Path\n"
        "pid = os.fork()\n"
        "if pid == 0:\n"
        f" Path({str(child_pid_path)!r}).write_text(str(os.getpid()))\n"
        " time.sleep(30)\n"
        "else:\n"
        f" while not Path({str(child_pid_path)!r}).exists(): time.sleep(0.01)\n"
    )
    original_popen = subprocess.Popen
    processes = []

    def start_local_process(command, **kwargs):
        proc = original_popen([sys.executable, "-c", script], **kwargs)
        processes.append(proc)
        return proc

    monkeypatch.setattr("ytdlpcli.infrastructure.formats.subprocess.Popen", start_local_process)
    monkeypatch.setattr("ytdlpcli.infrastructure.formats.FORMAT_FETCH_TIMEOUT_SECONDS", 0.5)
    finished = threading.Event()
    errors = []

    def fetch():
        try:
            fetch_info_json("https://example.invalid/video")
        except FormatFetchError as exc:
            errors.append(exc)
        finally:
            finished.set()

    worker = threading.Thread(target=fetch, daemon=True)
    worker.start()
    try:
        assert finished.wait(timeout=3), "タイムアウト後も子の出力を待ち続けています"
        assert len(errors) == 1
        assert isinstance(errors[0], FormatFetchError)
        child_pid = child_pid_path.read_text()
        with original_popen(
            ["ps", "-p", child_pid, "-o", "stat="], stdout=subprocess.PIPE, text=True
        ) as status:
            child_state = status.communicate(timeout=3)[0].strip()
        assert not child_state or child_state.startswith("Z"), "子プロセスが動き続けています"
    finally:
        if child_pid_path.exists():
            try:
                os.kill(int(child_pid_path.read_text()), signal.SIGKILL)
            except ProcessLookupError:
                pass
        for proc in processes:
            if proc.poll() is None:
                proc.kill()
        worker.join(timeout=3)
        assert not worker.is_alive()
