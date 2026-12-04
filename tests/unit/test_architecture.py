import ast
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src" / "quizapp"

# Each layer may import only these quizapp sub-packages. Root modules (config, app, container) are
# composition code and are checked separately below.
ALLOWED_LAYER_IMPORTS: dict[str, set[str]] = {
    "domain": {"domain"},
    "application": {"domain", "application"},
    "infrastructure": {"domain", "application", "infrastructure"},
    "presentation": {"domain", "application", "presentation"},
}
PURE_LAYERS = {"domain", "application"}
COMPOSITION_ONLY_MODULES = {"quizapp.container", "quizapp.app"}


def _absolute_imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path}: relative imports are not allowed"
            modules.append(node.module or "")
    return modules


def _layer_files() -> list[tuple[str, Path]]:
    return [
        (layer, path)
        for layer in ALLOWED_LAYER_IMPORTS
        for path in sorted((SRC / layer).rglob("*.py"))
    ]


def _violations(layer: str, path: Path) -> list[str]:
    found: list[str] = []
    for module in _absolute_imports(path):
        root = module.split(".")[0]
        if root != "quizapp":
            if layer in PURE_LAYERS and module.split(".")[0] not in sys.stdlib_module_names:
                found.append(f"third-party import {module}")
            continue
        if module in COMPOSITION_ONLY_MODULES:
            found.append(f"imports composition module {module}")
            continue
        parts = module.split(".")
        if len(parts) == 1:
            continue
        target = parts[1]
        if len(parts) == 2 and target in {"config", "redaction"} and layer not in PURE_LAYERS:
            continue
        if len(parts) == 2 and target in {"config", "redaction"}:
            found.append(f"imports root module {module}")
        elif target not in ALLOWED_LAYER_IMPORTS[layer]:
            found.append(f"imports {module}")
    return found


@pytest.mark.parametrize(("layer", "path"), _layer_files(), ids=lambda v: getattr(v, "name", str(v)))
def test_layer_import_rules(layer: str, path: Path) -> None:
    assert _violations(layer, path) == []


def test_architecture_scan_covers_every_layer() -> None:
    scanned = {layer for layer, _ in _layer_files()}
    assert scanned == set(ALLOWED_LAYER_IMPORTS)
