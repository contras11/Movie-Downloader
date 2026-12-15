from dataclasses import dataclass


@dataclass(frozen=True)
class VideoFormat:
    format_id: str
    ext: str
    width: int | None
    height: int | None
    fps: float | None
    vcodec: str
    tbr: float | None  # total bitrate (kbps)
    filesize: int | None  # bytes (may be None)


def format_string_for_mode(mode: str) -> str:
    """モードに対応するyt-dlpフォーマット文字列を返す"""
    if mode == "auto":
        return "bestvideo+bestaudio/best"
    if mode == "mp4":
        return "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"
    if mode == "audio":
        return "bestaudio/best"
    raise ValueError(mode)


def ranked_formats(formats: list[VideoFormat], limit: int) -> list[VideoFormat]:
    def quality(fmt: VideoFormat):
        return fmt.height or 0, fmt.fps or 0, fmt.tbr or 0

    return sorted(formats, key=quality, reverse=True)[:limit]
