"""Every `from backend.x import name`, the ones inside functions included, names something that exists.

Sources import helpers lazily, so a helper removed from one module broke another only when that
source next ran, as a failed run instead of a failed start."""
import ast
import importlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_every_backend_import_resolves():
    missing = []
    for path in sorted((ROOT / "backend").rglob("*.py")):
        if "tests" in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.ImportFrom) or node.level or not (node.module or "").startswith("backend"):
                continue
            module = importlib.import_module(node.module)
            for alias in node.names:
                if alias.name == "*" or hasattr(module, alias.name):
                    continue
                try:
                    importlib.import_module(f"{node.module}.{alias.name}")
                except ImportError:
                    missing.append(f"{path.relative_to(ROOT)}:{node.lineno} {node.module}.{alias.name}")
    assert not missing
