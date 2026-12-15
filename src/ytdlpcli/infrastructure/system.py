import signal
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager, suppress

from ..application.download import CancelController


@contextmanager
def managed_signal_handlers(controller: CancelController) -> Iterator[None]:
    """実行中だけシグナルハンドラーを差し替え、終了時に復元する。"""

    def handler(sig, frame):
        controller.cancel_all("user")

    previous_handlers = {sig: signal.getsignal(sig) for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        for sig in previous_handlers:
            signal.signal(sig, handler)
        yield
    finally:
        for sig, previous in previous_handlers.items():
            signal.signal(sig, previous)


def prevent_sleep_start() -> subprocess.Popen | None:
    # caffeinateを使ってスリープ防止（macOS）

    try:
        return subprocess.Popen(["caffeinate", "-dimsu"])
    except OSError:
        return None


def prevent_sleep_stop(proc) -> None:
    with suppress(OSError):
        if proc and proc.poll() is None:
            proc.terminate()
