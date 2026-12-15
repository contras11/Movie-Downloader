"""CLIの起動時に入出力とアプリケーションの処理を組み合わせる。"""

import os
from dataclasses import replace

from .application.config import load_config_with_recovery, update_config
from .application.download import CancelController, create_jobs, execute_parallel
from .domain.download import exit_code
from .infrastructure.config import JsonConfigStore
from .infrastructure.formats import list_video_formats
from .infrastructure.system import (
    managed_signal_handlers,
    prevent_sleep_start,
    prevent_sleep_stop,
)
from .infrastructure.ytdlp import make_job
from .presentation.cli import config_changes, read_urls, run_cli
from .presentation.ui import (
    FormatSelector,
    RichProgress,
    console,
    print_summary,
    show_recovery,
)

DEFAULT_CONFIG_PATH = os.path.expanduser("~/.ytdlpcli.json")


def _load_config_for_cli():
    result = load_config_with_recovery(JsonConfigStore(DEFAULT_CONFIG_PATH))
    show_recovery(result)
    return result.config


def _cmd_init_config(args) -> int:
    cfg = _load_config_for_cli()
    JsonConfigStore(DEFAULT_CONFIG_PATH).save(cfg)
    console.print(f"設定ファイルを作成/更新しました: {DEFAULT_CONFIG_PATH}", markup=False)
    return 0


def _cmd_run(args) -> int:
    cfg = replace(_load_config_for_cli(), **config_changes(args))

    urls = read_urls(args)
    if not urls:
        console.print("URLが入力されていません。終了します。")
        return 0

    selector = FormatSelector(console)
    mode = args.mode if args.mode is not None else selector.choose_mode(cfg)

    # スリープ防止
    caffeinate_proc = None
    if cfg.prevent_sleep:
        caffeinate_proc = prevent_sleep_start()
        if caffeinate_proc:
            console.print("スリープ防止: 有効")
        else:
            console.print("スリープ防止: 有効化に失敗（caffeinateが使えない可能性）")

    try:
        # 選択中のCtrl+Cは通常の入力中断として扱う。
        jobs = create_jobs(urls, mode, cfg.format_list_limit, list_video_formats, selector)
        controller = CancelController()
        progress = RichProgress()
        with managed_signal_handlers(controller), progress.display:
            results = execute_parallel(jobs, cfg, controller, make_job, progress)
    finally:
        prevent_sleep_stop(caffeinate_proc)

    print_summary(results, cfg.continue_on_error)
    return exit_code(results, controller.reason == "user")


def _cmd_config(args) -> int:
    cfg = _load_config_for_cli()

    changes = config_changes(args, prefix="set_")
    if changes:
        update_config(JsonConfigStore(DEFAULT_CONFIG_PATH), cfg, changes)
        console.print(f"設定を更新しました: {DEFAULT_CONFIG_PATH}", markup=False)
    else:
        console.print(f"設定ファイル: {DEFAULT_CONFIG_PATH}", markup=False)
        console.print(cfg)

    return 0


def main() -> None:
    run_cli({"init-config": _cmd_init_config, "run": _cmd_run, "config": _cmd_config})
