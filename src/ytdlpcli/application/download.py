import threading
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from ..domain.config import AppConfig
from ..domain.download import DownloadResult, DownloadSpec
from ..domain.formats import VideoFormat, format_string_for_mode, ranked_formats
from ..exceptions import FormatFetchError, YtdlpNotFoundError
from .ports import DownloadJob, FormatView, ProgressView


class CancelController:
    """キャンセル制御を管理するクラス"""

    def __init__(self):
        self.cancel_event = threading.Event()
        self.reason: str | None = None
        self._jobs: list[DownloadJob] = []
        self._lock = threading.RLock()

    def register(self, job: DownloadJob) -> None:
        """ジョブを登録"""
        with self._lock:
            self._jobs.append(job)

    def unregister(self, job: DownloadJob) -> None:
        """終了済みのプロセスを後続のキャンセル対象から外す。"""
        with self._lock:
            self._jobs.remove(job)

    def cancel_all(self, reason: str = "user") -> None:
        """全てのジョブをキャンセル"""
        with self._lock:
            if self.reason is None:
                self.reason = reason
            self.cancel_event.set()
            jobs = tuple(self._jobs)
        for job in jobs:
            job.terminate()


def _run_one(
    job: DownloadJob, controller: CancelController, continue_on_error: bool = True
) -> tuple[int, str | None, str]:
    """
    1ジョブの実行（別スレッドで呼ばれる）
    """
    controller.register(job)
    try:
        if controller.cancel_event.is_set():
            return (130, None, "Cancelled before start")

        job.start()
        if controller.cancel_event.is_set():
            # process生成とキャンセルが競合しても、起動後にもう一度停止を保証する。
            job.terminate()
        rc = job.wait()
        if controller.cancel_event.is_set():
            rc = 130
        elif rc != 0 and not continue_on_error:
            controller.cancel_all("error")
        return (rc, job.output_path, job.stderr_tail)
    except YtdlpNotFoundError:
        controller.cancel_all("dependency_error")
        raise
    except Exception:
        if not continue_on_error:
            controller.cancel_all("error")
        raise
    finally:
        controller.unregister(job)


def create_jobs(
    urls: list[str],
    mode: str,
    limit: int,
    fetch: Callable[[str], list[VideoFormat]],
    view: FormatView,
) -> list[DownloadSpec]:
    if mode != "ask":
        fmt = format_string_for_mode(mode)
        return [DownloadSpec(url, fmt, mode == "audio") for url in urls]

    jobs = []
    for url in urls:
        view.announce(url)
        fmt = format_string_for_mode("auto")
        try:
            formats = ranked_formats(fetch(url), limit)
        except FormatFetchError as exc:
            view.fallback(str(exc))
        else:
            if formats:
                index = view.select_by_number(formats)
                fmt = f"{formats[index - 1].format_id}+bestaudio/best"
            else:
                view.fallback(None)
        jobs.append(DownloadSpec(url, fmt, False))
    return jobs


def execute_parallel(
    specs: list[DownloadSpec],
    cfg: AppConfig,
    controller: CancelController,
    make_job: Callable[[DownloadSpec, AppConfig], DownloadJob],
    progress: ProgressView,
) -> list[DownloadResult]:
    results = []
    pending = {}
    with ThreadPoolExecutor(max_workers=cfg.max_workers) as pool:
        for spec in specs:
            job = make_job(spec, cfg)
            task = progress.add(spec.url)
            future = pool.submit(_run_one, job, controller, cfg.continue_on_error)
            pending[future] = (spec.url, task, job)

        cancel_marked = False
        while pending:
            done, _ = wait(pending, timeout=0.2, return_when=FIRST_COMPLETED)
            cancelled = controller.cancel_event.is_set()
            for future, (url, task, job) in list(pending.items()):
                progress.update(task, job.poll_progress())
                if future not in done:
                    if cancelled and not cancel_marked:
                        progress.finish(task, url, 130)
                    continue

                error = future.exception()
                if isinstance(error, YtdlpNotFoundError):
                    progress.error(str(error))
                    code, output, detail = 2, None, str(error)
                elif isinstance(error, Exception):
                    code, output, detail = 1, None, str(error)
                else:
                    code, output, detail = future.result()
                results.append(DownloadResult(url, code, output, detail))
                progress.finish(task, url, code)
                del pending[future]
            cancel_marked = cancelled
    return results
