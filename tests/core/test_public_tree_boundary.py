from __future__ import annotations

from pathlib import Path
from typing import Final


PROJECT_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
EXCLUDED_PUBLIC_DIRS: Final[tuple[str, ...]] = (
    "attic",
    "dist",
    "evals",
    "docs/ai",
    "control-plane",
    ".omo",
    ".playwright-mcp",
)
EXCLUDED_PUBLIC_FILES: Final[tuple[str, ...]] = (
    "sessions.sqlite3",
    ".debug-journal.md",
)


def test_public_tree_excludes_private_and_regenerated_state() -> None:
    existing_dirs = [
        name for name in EXCLUDED_PUBLIC_DIRS if (PROJECT_ROOT / name).exists()
    ]
    existing_files = [
        name for name in EXCLUDED_PUBLIC_FILES if (PROJECT_ROOT / name).exists()
    ]

    assert existing_dirs == []
    assert existing_files == []


def test_python_module_entrypoint_uses_product_cli() -> None:
    entrypoint = (PROJECT_ROOT / "src/siglum/__main__.py").read_text(encoding="utf-8")

    assert "from siglum.cli_main import app" in entrypoint
    assert "from siglum.cli import app" not in entrypoint
