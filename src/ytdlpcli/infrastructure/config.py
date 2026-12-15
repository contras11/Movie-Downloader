import json
import os
import tempfile
from dataclasses import asdict
from datetime import datetime

from ..domain.config import AppConfig
from ..exceptions import ConfigError


class JsonConfigStore:
    def __init__(self, path: str):
        self.path = path

    def read(self) -> object:
        try:
            with open(self.path, encoding="utf-8") as source:
                return json.load(source)
        except FileNotFoundError:
            raise
        except OSError as exc:
            raise ConfigError(f"設定ファイルを読み込めませんでした: {exc}") from exc

    def backup(self) -> str:
        path = self.path
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        candidate = f"{path}.invalid-{timestamp}"
        suffix = 1
        while os.path.exists(candidate):
            candidate = f"{path}.invalid-{timestamp}-{suffix}"
            suffix += 1
        try:
            os.replace(path, candidate)
        except OSError as exc:
            raise ConfigError(f"不正な設定ファイルを退避できませんでした: {exc}") from exc
        return candidate

    def save(self, cfg: AppConfig) -> None:
        """一時ファイルへ書き込んでから置換し、途中終了による破損を防ぐ。"""
        path = self.path
        parent = os.path.dirname(path) or "."
        try:
            os.makedirs(parent, exist_ok=True)
            fd, temporary_path = tempfile.mkstemp(prefix=f".{os.path.basename(path)}.", dir=parent, text=True)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as file_handle:
                    json.dump(asdict(cfg), file_handle, ensure_ascii=False, indent=2)
                    file_handle.write("\n")
                    file_handle.flush()
                    os.fsync(file_handle.fileno())
                os.replace(temporary_path, path)
            except Exception:
                try:
                    os.unlink(temporary_path)
                except FileNotFoundError:
                    pass
                raise
        except OSError as exc:
            raise ConfigError(f"設定ファイルを保存できませんでした: {exc}") from exc
