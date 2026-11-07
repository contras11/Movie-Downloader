from __future__ import annotations

import json
import os
import signal
import subprocess
from dataclasses import dataclass
from typing import List, Optional

from .exceptions import YtdlpNotFoundError, FormatFetchError

FORMAT_FETCH_TIMEOUT_SECONDS = 60


@dataclass(frozen=True)
class VideoFormat:
    format_id: str
    ext: str
    width: Optional[int]
    height: Optional[int]
    fps: Optional[float]
    vcodec: str
    tbr: Optional[float]  # total bitrate (kbps)
    filesize: Optional[int]  # bytes (may be None)

    @property
    def label(self) -> str:
        # UI向けに簡潔なラベルを作る
        res = (
            f"{self.width}x{self.height}"
            if self.width and self.height
            else (f"{self.height}p" if self.height else "unknown")
        )
        fps = f"{int(self.fps)}fps" if self.fps else ""
        tbr = f"{int(self.tbr)}kbps" if self.tbr else ""
        size = f"{self.filesize/1024/1024:.0f}MiB" if self.filesize else ""
        parts = [part for part in [res, fps, self.ext, self.vcodec, tbr, size] if part]
        return " / ".join(parts)


def fetch_info_json(url: str) -> dict:
    # -J はJSON、--no-playlistで単体、--no-warningsでノイズ低減
    cmd = ["yt-dlp", "-J", "--no-playlist", "--no-warnings", "--", url]
    try:
        with subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            start_new_session=True,
        ) as process:
            try:
                stdout, stderr = process.communicate(timeout=FORMAT_FETCH_TIMEOUT_SECONDS)
            except BaseException:
                # タイムアウトや入力中断では、出力を保持する補助プロセスも停止する。
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.communicate()
                raise
    except FileNotFoundError as e:
        raise YtdlpNotFoundError() from e
    except subprocess.TimeoutExpired as exc:
        raise FormatFetchError(
            f"フォーマット情報の取得が{FORMAT_FETCH_TIMEOUT_SECONDS}秒でタイムアウトしました"
        ) from exc

    if process.returncode != 0:
        raise FormatFetchError(stderr.strip() or "yt-dlp -J failed")
    try:
        info = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise FormatFetchError("yt-dlpのフォーマット情報を解析できませんでした") from exc
    if not isinstance(info, dict):
        raise FormatFetchError("yt-dlpのフォーマット情報が不正です")
    return info


def list_video_formats(url: str) -> List[VideoFormat]:
    info = fetch_info_json(url)
    formats = info.get("formats", [])
    out: List[VideoFormat] = []

    for fmt in formats:
        vcodec = fmt.get("vcodec")
        acodec = fmt.get("acodec")
        # 映像のみ候補：vcodecあり、acodecなし
        if not vcodec or vcodec == "none":
            continue
        if acodec and acodec != "none":
            # 統合フォーマットはスキップし、映像のみを優先
            continue

        out.append(
            VideoFormat(
                format_id=str(fmt.get("format_id")),
                ext=str(fmt.get("ext") or ""),
                width=fmt.get("width"),
                height=fmt.get("height"),
                fps=fmt.get("fps"),
                vcodec=str(vcodec),
                tbr=fmt.get("tbr"),
                filesize=fmt.get("filesize") or fmt.get("filesize_approx"),
            )
        )

    # 高画質優先でソート：height -> fps -> tbr
    def key(fmt: VideoFormat):
        return (
            fmt.height or 0,
            fmt.fps or 0,
            fmt.tbr or 0,
        )

    out.sort(key=key, reverse=True)
    return out
