from __future__ import annotations

import json
import os
import signal
import subprocess

from ..domain.formats import VideoFormat
from ..exceptions import FormatFetchError, YtdlpNotFoundError

FORMAT_FETCH_TIMEOUT_SECONDS = 60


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


def list_video_formats(url: str) -> list[VideoFormat]:
    info = fetch_info_json(url)
    formats = info.get("formats", [])
    out: list[VideoFormat] = []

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

    return out
