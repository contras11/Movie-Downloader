from dataclasses import dataclass
from typing import NamedTuple


@dataclass(frozen=True)
class DownloadSpec:
    """1件のダウンロードに必要な入力を明示的に保持する。"""

    url: str
    format_selector: str
    audio_only: bool


@dataclass
class ProgressSnapshot:
    downloaded: int = 0
    total: int = 0
    eta: int = -1
    speed: int = -1


class DownloadResult(NamedTuple):
    url: str
    code: int
    output: str | None
    detail: str


def exit_code(results: list[DownloadResult], cancelled_by_user: bool) -> int:
    if cancelled_by_user:
        return 130
    if any(result.code == 2 for result in results):
        return 2
    return 1 if any(result.code for result in results) else 0
