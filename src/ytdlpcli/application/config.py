from dataclasses import dataclass, replace

from ..domain.config import AppConfig, normalize_config
from .ports import ConfigStore


@dataclass(frozen=True)
class ConfigLoadResult:
    """設定の読み込み結果と、自動復旧の内容を保持する。"""

    config: AppConfig
    backup_path: str | None = None
    corrected_fields: tuple[str, ...] = ()
    recovery_reason: str | None = None
    created: bool = False


def load_config_with_recovery(store: ConfigStore) -> ConfigLoadResult:
    corrected = ()
    try:
        data = store.read()
    except FileNotFoundError:
        cfg = AppConfig()
        store.save(cfg)
        return ConfigLoadResult(cfg, created=True)
    except ValueError as exc:
        reason = str(exc)
        cfg = AppConfig()
    else:
        if isinstance(data, dict):
            cfg, corrected = normalize_config(data)
            if not corrected:
                return ConfigLoadResult(cfg)
            reason = "不正な設定値を既定値へ補正しました"
        else:
            reason = "設定JSONのルートはオブジェクトである必要があります"
            cfg = AppConfig()

    # 退避に失敗した場合は元のファイルを上書きしない。
    backup_path = store.backup()
    store.save(cfg)
    return ConfigLoadResult(cfg, backup_path, corrected, reason)


def update_config(store: ConfigStore, cfg: AppConfig, changes: dict) -> None:
    store.save(replace(cfg, **changes))
