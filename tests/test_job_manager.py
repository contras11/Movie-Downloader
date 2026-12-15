"""
ダウンロードと中断処理のテスト
"""

import signal
import threading
from unittest.mock import Mock

import pytest

from ytdlpcli.application.download import (
    CancelController,
    _run_one,
    create_jobs,
    execute_parallel,
)
from ytdlpcli.domain.config import AppConfig
from ytdlpcli.domain.download import DownloadSpec, ProgressSnapshot
from ytdlpcli.domain.formats import format_string_for_mode
from ytdlpcli.exceptions import YtdlpNotFoundError
from ytdlpcli.infrastructure.system import managed_signal_handlers
from ytdlpcli.infrastructure.ytdlp import YtDlpJob


def test_cancel_controller_initial_state():
    """CancelControllerの初期状態が正しい"""
    controller = CancelController()
    assert not controller.cancel_event.is_set()
    assert controller.reason is None


def test_cancel_controller_cancel_all():
    """cancel_all()が正しく動作する"""
    controller = CancelController()

    mock_job = Mock(spec=YtDlpJob)
    controller.register(mock_job)

    controller.cancel_all("user")

    assert controller.cancel_event.is_set()
    assert controller.reason == "user"
    mock_job.terminate.assert_called_once()


def test_format_string_for_mode_auto():
    """autoモードのフォーマット文字列が正しい"""
    assert format_string_for_mode("auto") == "bestvideo+bestaudio/best"


def test_format_string_for_mode_mp4():
    """mp4モードのフォーマット文字列が正しい"""
    result = format_string_for_mode("mp4")
    assert "mp4" in result
    assert "bestvideo" in result


def test_format_string_for_mode_invalid():
    """無効なモードでValueErrorが発生する"""
    with pytest.raises(ValueError):
        format_string_for_mode("invalid")


def test_create_jobs_keeps_audio_mode_in_each_spec():
    """音声モードが暗黙状態ではなくジョブ仕様へ保持される"""
    specs = create_jobs(["https://example.com/a", "https://example.com/b"], "audio", 12, Mock(), Mock())

    assert [spec.audio_only for spec in specs] == [True, True]
    assert all(spec.format_selector == "bestaudio/best" for spec in specs)


def test_managed_signal_handlers_restore_previous_handlers():
    """コンテキスト終了時にSIGINT/SIGTERMのハンドラーを復元する"""
    previous_int = signal.getsignal(signal.SIGINT)
    previous_term = signal.getsignal(signal.SIGTERM)

    with managed_signal_handlers(CancelController()):
        assert signal.getsignal(signal.SIGINT) != previous_int
        assert signal.getsignal(signal.SIGTERM) != previous_term

    assert signal.getsignal(signal.SIGINT) == previous_int
    assert signal.getsignal(signal.SIGTERM) == previous_term


def test_run_one_does_not_start_when_already_cancelled():
    """開始待ちジョブはキャンセル後に新規プロセスを起動しない"""
    controller = CancelController()
    controller.cancel_all("user")
    job = Mock(spec=YtDlpJob)

    result = _run_one(job, controller)

    assert result == (130, None, "Cancelled before start")
    job.start.assert_not_called()


def test_run_one_cancels_process_created_during_cancellation():
    """起動処理の途中でキャンセルされても、生成後のプロセスを停止する"""
    controller = CancelController()
    job = Mock(spec=YtDlpJob, output_path=None, stderr_tail="")
    job.start.side_effect = lambda: controller.cancel_all("user")
    job.wait.return_value = -signal.SIGTERM

    assert _run_one(job, controller) == (130, None, "")
    assert job.terminate.call_count >= 1


@pytest.mark.parametrize("cancel_during", ["start", "wait"])
def test_run_one_reports_cancellation_when_process_exits_zero(cancel_during):
    """中断中に親が正常終了しても、未完了のジョブを成功扱いしない。"""
    controller = CancelController()
    job = Mock(spec=YtDlpJob, output_path=None, stderr_tail="")
    job.wait.return_value = 0

    def cancel():
        controller.cancel_all("user")
        return 0

    getattr(job, cancel_during).side_effect = cancel

    assert _run_one(job, controller) == (130, None, "")
    job.terminate.assert_called()


def test_failure_cancels_queue_before_worker_returns():
    """主スレッドのポーリングを待たず、失敗直後に開始待ちを中断する"""
    controller = CancelController()
    failed = Mock(spec=YtDlpJob, output_path=None, stderr_tail="failure")
    failed.wait.return_value = 1
    queued = Mock(spec=YtDlpJob)

    assert _run_one(failed, controller, continue_on_error=False) == (1, None, "failure")
    assert controller.cancel_event.is_set()
    assert controller.reason == "error"
    assert _run_one(queued, controller) == (130, None, "Cancelled before start")
    queued.start.assert_not_called()


@pytest.mark.parametrize("dependency_error", [False, True])
def test_worker_stops_queued_jobs_before_polling(dependency_error):
    """失敗が発生したワーカー自身が、待機中ジョブの開始を止める"""
    controller = CancelController()
    cfg = AppConfig(max_workers=1, continue_on_error=dependency_error)
    instances = []

    def make_job(spec, cfg):
        job = Mock(spec=YtDlpJob, output_path=None, stderr_tail="failure")
        job.wait.return_value = 1
        job.poll_progress.return_value = ProgressSnapshot()
        if dependency_error:
            job.start.side_effect = YtdlpNotFoundError()
        instances.append(job)
        return job

    specs = [DownloadSpec(f"https://example.invalid/{i}", "best", False) for i in range(3)]
    results = execute_parallel(specs, cfg, controller, make_job, Mock())

    instances[0].start.assert_called_once()
    for job in instances[1:]:
        job.start.assert_not_called()
    assert sorted(rc for _, rc, _, _ in results) == ([2, 130, 130] if dependency_error else [1, 130, 130])


def test_cancel_all_does_not_hold_registry_lock_while_stopping_jobs():
    """停止処理中も、別ワーカーが登録を完了できる"""
    controller = CancelController()
    registered = threading.Event()
    job = Mock(spec=YtDlpJob)
    worker = threading.Thread(target=lambda: (controller.register(Mock()), registered.set()))

    def stop():
        worker.start()
        assert registered.wait(timeout=1)

    job.terminate.side_effect = stop
    controller.register(job)
    try:
        controller.cancel_all("user")
    finally:
        worker.join(timeout=2)


def test_completed_jobs_are_not_terminated_again():
    """完了したジョブを登録から外し、後続のキャンセル対象にしない"""
    controller = CancelController()
    job = Mock(spec=YtDlpJob, output_path=None, stderr_tail="")
    job.wait.return_value = 0

    assert _run_one(job, controller) == (0, None, "")
    controller.cancel_all("user")

    job.terminate.assert_not_called()


def test_ask_mode_ranks_and_limits_choices_for_each_url():
    from ytdlpcli.domain.formats import VideoFormat

    low = VideoFormat("1", "mp4", None, 480, 25, "h264", None, None)
    high = VideoFormat("2", "mp4", None, 1080, 30, "h264", None, None)
    fetch = Mock(side_effect=[[low, high], []])
    view = Mock()
    view.select_by_number.return_value = 1
    specs = create_jobs(["a", "b"], "ask", 1, fetch, view)

    view.select_by_number.assert_called_once_with([high])
    view.fallback.assert_called_once_with(None)
    assert specs == [
        DownloadSpec("a", "2+bestaudio/best", False),
        DownloadSpec("b", "bestvideo+bestaudio/best", False),
    ]


@pytest.mark.parametrize(
    "codes,user,expected",
    [
        ([0, 0], False, 0),
        ([0, 1, 130], False, 1),
        ([130, 2], False, 2),
        ([2, 130], True, 130),
    ],
)
def test_download_exit_code(codes, user, expected):
    from ytdlpcli.domain.download import DownloadResult, exit_code

    results = [DownloadResult("url", code, None, "") for code in codes]
    assert exit_code(results, user) == expected
