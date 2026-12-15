"""内側の層で画面や外部コマンドに依存する変更を検出する。"""

import ast
from importlib.util import resolve_name
from pathlib import Path

import pytest


@pytest.mark.parametrize("layer", ["domain", "application"])
def test_dependencies_point_inward(layer):
    root = Path(__file__).parents[1] / "src" / "ytdlpcli"
    allowed = {"domain", "exceptions", layer}
    for source in (root / layer).rglob("*.py"):
        package = ".".join(source.parent.relative_to(root.parent).parts)
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom):
                base = resolve_name("." * node.level + (node.module or ""), package)
                names = [f"{base}.{alias.name}" for alias in node.names]
            elif isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            else:
                continue
            for name in names:
                module, _, rest = name.partition(".")
                location = f"{source}:{node.lineno} → {name}"
                assert module not in {"rich", "argparse", "subprocess", "signal"}, location
                if module == "ytdlpcli":
                    assert rest.split(".")[0] in allowed, location
