import os
from collections.abc import Callable
from dataclasses import dataclass, fields
from typing import Any


@dataclass
class AppConfig:
    # 保存先（設定で変更可能）
    download_dir: str = os.path.expanduser("~/Downloads")

    # 既定動作：最高品質（自動）
    # "auto" = 最高品質（bestvideo+bestaudio）
    # "mp4"  = mp4優先（bestvideo[ext=mp4]+bestaudio[ext=m4a]...）
    # "ask"  = 毎回フォーマット番号選択
    format_mode: str = "auto"

    # mp4コンテナに統合（高互換）
    merge_output_format: str = "mp4"

    # 並列数
    max_workers: int = 2

    # スリープ防止（macOS caffeinate）
    prevent_sleep: bool = True

    # フォーマット一覧表示の最大件数（上位だけ見せる）
    format_list_limit: int = 12

    # リトライ（yt-dlp側に渡す）
    retries: int = 3

    # 失敗時に次へ進むか
    continue_on_error: bool = True

    # 音声抽出時のフォーマット（mp3/m4a/opus/flac/wav）
    audio_format: str = "mp3"


FORMAT_MODES = frozenset({"auto", "mp4", "ask", "audio"})
AUDIO_FORMATS = frozenset({"mp3", "m4a", "opus", "flac", "wav"})


def _is_nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_int_at_least(minimum: int) -> Callable[[Any], bool]:
    return lambda value: isinstance(value, int) and not isinstance(value, bool) and value >= minimum


_VALIDATORS: dict[str, Callable[[Any], bool]] = {
    "download_dir": _is_nonempty_string,
    "format_mode": lambda value: isinstance(value, str) and value in FORMAT_MODES,
    "merge_output_format": _is_nonempty_string,
    "max_workers": _is_int_at_least(1),
    "prevent_sleep": lambda value: isinstance(value, bool),
    "format_list_limit": _is_int_at_least(1),
    "retries": _is_int_at_least(0),
    "continue_on_error": lambda value: isinstance(value, bool),
    "audio_format": lambda value: isinstance(value, str) and value in AUDIO_FORMATS,
}


def normalize_config(data: dict[str, Any]) -> tuple[AppConfig, tuple[str, ...]]:
    cfg = AppConfig()
    corrected: list[str] = []
    known_fields = {field.name for field in fields(AppConfig)}
    for key in known_fields:
        if key not in data:
            continue
        value = data[key]
        if _VALIDATORS[key](value):
            setattr(cfg, key, value)
        else:
            corrected.append(key)

    cfg.download_dir = os.path.expanduser(cfg.download_dir)
    cfg.merge_output_format = cfg.merge_output_format.strip()
    return cfg, tuple(sorted(corrected))
