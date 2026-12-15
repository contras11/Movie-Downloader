"""
ytdlpcli.presentation.ui
~~~~~~~~~~~

ユーザーインターフェース関連の機能を提供します。
"""

from __future__ import annotations

from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.progress import BarColumn, Progress, TaskID, TextColumn
from rich.prompt import IntPrompt, Prompt
from rich.table import Table
from rich.text import Text

from ..application.config import ConfigLoadResult
from ..domain.config import AppConfig
from ..domain.download import DownloadResult, ProgressSnapshot
from ..domain.formats import VideoFormat

console = Console()


class Formatter:
    """UI表示用のフォーマッティングユーティリティ"""

    @staticmethod
    def bytes(byte_count: int) -> str:
        """バイト数を人間が読める単位に変換"""
        if byte_count < 0:
            return "--"
        units = ["B", "KiB", "MiB", "GiB", "TiB"]
        value = float(byte_count)
        for unit in units:
            if value < 1024 or unit == units[-1]:
                if unit == "B":
                    return f"{int(value)}{unit}"
                return f"{value:.1f}{unit}"
            value /= 1024
        return f"{int(value)}B"

    @staticmethod
    def speed(bytes_per_second: int) -> str:
        """速度の表示（未確定は--）"""
        if bytes_per_second <= 0:
            return "--"
        return f"{Formatter.bytes(bytes_per_second)}/s"

    @staticmethod
    def eta(seconds: int) -> str:
        """ETAの表示（未確定は--）"""
        if seconds < 0:
            return "--"
        total_seconds = int(seconds)
        minutes, sec = divmod(total_seconds, 60)
        hours, minutes = divmod(minutes, 60)
        if hours > 0:
            return f"{hours}h{minutes:02d}m"
        if minutes > 0:
            return f"{minutes}m{sec:02d}s"
        return f"{sec}s"

    @staticmethod
    def download(downloaded: int, total: int) -> str:
        """DL量を「downloaded / total」で表示"""
        if downloaded < 0 and total <= 0:
            return "-- / --"
        if total <= 0:
            return f"{Formatter.bytes(downloaded)} / --"
        if downloaded < 0:
            return f"-- / {Formatter.bytes(total)}"
        return f"{Formatter.bytes(downloaded)} / {Formatter.bytes(total)}"

    @staticmethod
    def percent(downloaded: int, total: int) -> str:
        """総容量が不明な場合は割合を表示しない"""
        if total > 0 and downloaded >= 0:
            return f"{(downloaded / total) * 100:>5.1f}%"
        return "--.-%"

    @staticmethod
    def short_url(url: str) -> str:
        """UIの見やすさ優先で短縮"""
        if "watch?v=" in url:
            vid = url.split("watch?v=", 1)[1].split("&", 1)[0]
            return f"youtube:{vid}"
        if len(url) > 40:
            return url[:37] + "..."
        return url

    @staticmethod
    def error_detail(tail: str, max_lines: int = 3, max_chars: int = 500) -> str:
        """失敗ログから末尾の意味ある行だけを読みやすく抽出する。"""
        lines = [line.strip() for line in tail.splitlines() if line.strip()]
        detail = "\n".join(lines[-max_lines:])
        if len(detail) > max_chars:
            detail = "…" + detail[-(max_chars - 1) :]
        return detail

    @staticmethod
    def video_label(fmt: VideoFormat) -> str:
        # UI向けに簡潔なラベルを作る
        res = (
            f"{fmt.width}x{fmt.height}"
            if fmt.width and fmt.height
            else (f"{fmt.height}p" if fmt.height else "unknown")
        )
        fps = f"{int(fmt.fps)}fps" if fmt.fps else ""
        tbr = f"{int(fmt.tbr)}kbps" if fmt.tbr else ""
        size = f"{fmt.filesize / 1024 / 1024:.0f}MiB" if fmt.filesize else ""
        parts = [part for part in [res, fps, fmt.ext, fmt.vcodec, tbr, size] if part]
        return " / ".join(parts)


class FormatSelector:
    """フォーマット選択UI"""

    def __init__(self, console: Console):
        self.console = console

    def choose_mode(self, cfg: AppConfig) -> str:
        """ダウンロード方式を選択"""
        self.console.print("\nダウンロード方式:")
        self.console.print("1) 最高品質（自動）")
        self.console.print("2) mp4優先（互換性重視）")
        self.console.print("3) 今回だけフォーマットを選ぶ（番号選択）")
        self.console.print("4) 音声のみ（mp3/m4a等）")
        default_map = {"auto": "1", "mp4": "2", "ask": "3", "audio": "4"}
        default = default_map.get(cfg.format_mode, "1")
        choice = Prompt.ask("> ", choices=["1", "2", "3", "4"], default=default)
        return {"1": "auto", "2": "mp4", "3": "ask", "4": "audio"}[choice]

    def announce(self, url: str) -> None:
        self.console.print(Panel.fit(Text(f"フォーマット選択: {url}"), title="選択", border_style="cyan"))

    def fallback(self, error: str | None) -> None:
        if error is None:
            self.console.print(
                "[yellow]フォーマット取得に失敗、最高品質（自動）にフォールバックします。[/yellow]"
            )
        else:
            self.console.print(
                Text(f"フォーマット取得に失敗したため、最高品質（自動）を使用します: {error}", style="yellow")
            )

    def select_by_number(self, formats: list[VideoFormat]) -> int:
        table = Table(title="映像フォーマット候補（上位）", show_lines=True)
        table.add_column("No", justify="right")
        table.add_column("format_id", justify="right")
        table.add_column("概要")

        for index, fmt in enumerate(formats, start=1):
            table.add_row(str(index), Text(fmt.format_id), Text(Formatter.video_label(fmt)))

        self.console.print(table)
        selected_index = IntPrompt.ask("選択番号", default=1)
        if selected_index < 1 or selected_index > len(formats):
            self.console.print("[yellow]範囲外のため 1 を採用します。[/yellow]")
            selected_index = 1

        return selected_index


def print_summary(results: list[DownloadResult], continue_on_error: bool) -> None:
    """結果サマリーを表示"""
    if not continue_on_error and any(rc not in (0, 130) for (_, rc, _, _) in results):
        console.print("[yellow]エラーが発生したため残りを中断しました。[/yellow]")

    table = Table(title="結果サマリ", show_lines=True)
    table.add_column("URL/ID")
    table.add_column("RC", justify="right")
    table.add_column("出力（推定）")
    table.add_column("メモ")

    for url, rc, out, tail in results:
        memo = "OK" if rc == 0 else ("CANCEL" if rc == 130 else "ERROR")
        out_disp = out or ""
        tail_disp = ""
        if rc not in (0, 130):
            tail_disp = Formatter.error_detail(tail)
        memo_text = memo + (f"\n{tail_disp}" if tail_disp else "")
        table.add_row(
            Text(Formatter.short_url(url)),
            str(rc),
            Text(out_disp),
            Text(memo_text),
        )

    console.print(table)


class RichProgress:
    def __init__(self):
        self.display = Progress(
            TextColumn("[bold]DL[/bold]"),
            BarColumn(),
            TextColumn("{task.fields[pct]}"),
            TextColumn("{task.fields[dl]}"),
            TextColumn("{task.fields[speed]}"),
            TextColumn("{task.fields[eta]}"),
            TextColumn("•"),
            TextColumn("{task.description}"),
            console=console,
            transient=False,
            refresh_per_second=8,
        )

    def add(self, url: str) -> TaskID:
        return self.display.add_task(
            description=escape(Formatter.short_url(url)),
            total=1.0,
            pct="--.-%",
            dl="-- / --",
            speed="--",
            eta="--",
        )

    def update(self, task: int, snapshot: ProgressSnapshot) -> None:
        downloaded, total = snapshot.downloaded, snapshot.total
        fraction = min(downloaded / total, 1.0) if total > 0 and downloaded >= 0 else 0.0
        self.display.update(
            TaskID(task),
            completed=fraction,
            total=1.0,
            pct=Formatter.percent(downloaded, total),
            dl=Formatter.download(downloaded, total),
            speed=Formatter.speed(snapshot.speed),
            eta=Formatter.eta(snapshot.eta),
        )

    def finish(self, task: int, url: str, code: int) -> None:
        status = "done" if code == 0 else "cancelled" if code == 130 else f"error {code}"
        self.display.update(
            TaskID(task),
            completed=1.0 if code == 0 else None,
            description=f"{escape(Formatter.short_url(url))} ({status})",
        )

    def error(self, message: str) -> None:
        console.print(Text(message, style="red"))


def show_recovery(result: ConfigLoadResult) -> None:
    if result.backup_path:
        console.print(Text(f"不正な設定ファイルを退避しました: {result.backup_path}", style="yellow"))
        if result.corrected_fields:
            fields = ", ".join(result.corrected_fields)
            console.print(Text(f"不正値を既定値へ補正しました: {fields}", style="yellow"))
        else:
            console.print(Text("既定の設定ファイルを再生成しました。", style="yellow"))
