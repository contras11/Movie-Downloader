import argparse
import os

from rich.text import Text

from ..domain.config import AUDIO_FORMATS, FORMAT_MODES
from ..exceptions import UrlFileReadError, YtdlpCliError
from .ui import console


def _read_urls_interactive() -> list[str]:
    console.print("URLを入力してください（空行で開始）:")
    urls: list[str] = []
    while True:
        try:
            line = input("> ").strip()
        except EOFError:
            break
        if not line:
            break
        urls.append(line)
    return urls


def _read_urls_from_args(args) -> list[str]:
    # 直接指定 or ファイル指定をまとめて取得
    urls: list[str] = []
    if args.url:
        urls.extend(args.url)
    if args.url_file:
        try:
            with open(args.url_file, "r", encoding="utf-8") as file_handle:
                for line in file_handle:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    urls.append(line)
        except (OSError, UnicodeError) as exc:
            raise UrlFileReadError(f"URLファイルの読み込みに失敗しました: {exc}") from exc
    return urls


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("1以上の整数を指定してください")
    return parsed


def _nonnegative_int(value: str) -> int:
    parsed = int(value)
    if parsed < 0:
        raise argparse.ArgumentTypeError("0以上の整数を指定してください")
    return parsed


def _nonempty_string(value: str) -> str:
    if not value.strip():
        raise argparse.ArgumentTypeError("空でない値を指定してください")
    return value


def config_changes(args, prefix: str = "") -> dict:
    changes = {}
    for name in (
        "workers",
        "prevent_sleep",
        "download_dir",
        "retries",
        "format_list_limit",
        "continue_on_error",
        "merge_output_format",
        "audio_format",
    ):
        value = getattr(args, prefix + name)
        if value is not None:
            key = "max_workers" if name == "workers" else name
            changes[key] = os.path.expanduser(value) if name == "download_dir" else value
    if prefix and args.set_mode is not None:
        changes["format_mode"] = args.set_mode
    return changes


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ytdlpcli", description="複数ジョブの進捗を表示する、macOS向けの対話型yt-dlpダウンローダー。"
    )
    subparsers = parser.add_subparsers(dest="cmd", required=True)

    subparsers.add_parser("init-config", help="~/.ytdlpcli.json を作成（存在していても正規化して保存）")

    run_parser = subparsers.add_parser("run", help="対話形式でURL入力→並列ダウンロード")
    run_parser.add_argument("--workers", type=_positive_int, default=None, help="並列数（設定を上書き）")
    run_parser.add_argument(
        "--download-dir", type=_nonempty_string, default=None, help="保存先（設定を上書き）"
    )
    run_parser.add_argument(
        "--prevent-sleep",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="スリープ防止（設定を上書き）",
    )
    run_parser.add_argument(
        "--mode", type=str, choices=["auto", "mp4", "ask", "audio"], default=None, help="auto/mp4/ask/audio"
    )
    run_parser.add_argument(
        "--audio-format",
        type=str,
        choices=["mp3", "m4a", "opus", "flac", "wav"],
        default=None,
        help="音声フォーマット（audioモード時）",
    )
    run_parser.add_argument(
        "--format-list-limit", type=_positive_int, default=None, help="フォーマット一覧の最大件数"
    )
    run_parser.add_argument("--retries", type=_nonnegative_int, default=None, help="yt-dlpのリトライ回数")
    run_parser.add_argument(
        "--continue-on-error",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="エラー時に続行するか",
    )
    run_parser.add_argument(
        "--merge-output-format", type=_nonempty_string, default=None, help="結合後のコンテナ形式"
    )
    run_parser.add_argument("--url", type=str, action="append", default=None, help="URLを直接指定（複数可）")
    run_parser.add_argument("--url-file", type=str, default=None, help="URL一覧ファイル（1行1URL）")

    config_parser = subparsers.add_parser("config", help="設定の表示/変更")
    config_parser.add_argument("--set-download-dir", type=_nonempty_string, default=None, help="保存先")
    config_parser.add_argument("--set-workers", type=_positive_int, default=None, help="並列数")
    config_parser.add_argument(
        "--set-mode", choices=sorted(FORMAT_MODES), default=None, help="auto/mp4/ask/audio"
    )
    config_parser.add_argument(
        "--set-prevent-sleep",
        dest="set_prevent_sleep",
        action="store_true",
        default=None,
        help="スリープ防止を有効にする",
    )
    config_parser.add_argument(
        "--set-no-prevent-sleep",
        dest="set_prevent_sleep",
        action="store_false",
        help="スリープ防止を無効にする",
    )
    config_parser.add_argument(
        "--set-format-list-limit", type=_positive_int, default=None, help="フォーマット一覧の最大件数"
    )
    config_parser.add_argument("--set-retries", type=_nonnegative_int, default=None, help="リトライ回数")
    config_parser.add_argument(
        "--set-continue-on-error",
        dest="set_continue_on_error",
        action="store_true",
        default=None,
        help="失敗時に続行する",
    )
    config_parser.add_argument(
        "--set-no-continue-on-error",
        dest="set_continue_on_error",
        action="store_false",
        help="失敗時に中断する",
    )
    config_parser.add_argument(
        "--set-merge-output-format", type=_nonempty_string, default=None, help="結合後のコンテナ形式"
    )
    config_parser.add_argument(
        "--set-audio-format",
        choices=sorted(AUDIO_FORMATS),
        default=None,
        help="音声フォーマット (mp3/m4a/opus/flac/wav)",
    )

    return parser


def read_urls(args) -> list[str]:
    return _read_urls_from_args(args) or _read_urls_interactive()


def run_cli(commands) -> None:
    parser = build_parser()
    try:
        args = parser.parse_args()
        rc = commands[args.cmd](args)
    except KeyboardInterrupt:
        console.print("\n中断しました。")
        rc = 130
    except EOFError:
        console.print("選択に必要な入力がありません。--mode などのオプションを指定してください。")
        rc = 2
    except YtdlpCliError as exc:
        console.print(Text(str(exc), style="red"))
        rc = 2
    raise SystemExit(rc)
