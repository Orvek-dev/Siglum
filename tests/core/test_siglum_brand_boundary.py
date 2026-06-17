from __future__ import annotations

from pathlib import Path
from typing import Final


PROJECT_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
TEXT_SUFFIXES: Final[frozenset[str]] = frozenset(
    {
        ".cfg",
        ".css",
        ".dockerignore",
        ".gitignore",
        ".ini",
        ".json",
        ".md",
        ".py",
        ".toml",
        ".txt",
        ".yaml",
        ".yml",
    }
)
SKIP_PARTS: Final[frozenset[str]] = frozenset(
    {
        ".git",
        ".pytest_cache",
        ".ruff_cache",
        ".venv",
        "__pycache__",
        "dist",
        "evals",
        "attic",
    }
)
FORBIDDEN_HEX: Final[tuple[str, ...]] = (
    "5a657573",
    "7a657573",
    "5a455553",
    "7a6575735f6167656e74",
    "2f7a657573",
    "782d7a657573",
    "5a4555535f534543524554",
    "6d6e656d65",
    "4d6e656d65",
    "4d4e454d45",
    "417468656e61",
    "5468756e646572626f6c74",
    "4165676973",
    "4d657263757279",
    "41706f6c6c6f",
    "48657068616573747573",
    "506f736569646f6e",
    "417274656d6973",
    "44656d65746572",
    "4f6c796d707573",
    "50726f6d657468657573",
)
FORBIDDEN_MARKERS: Final[tuple[str, ...]] = tuple(
    bytes.fromhex(value).decode("utf-8") for value in FORBIDDEN_HEX
)


def _public_text_files() -> tuple[Path, ...]:
    files: list[Path] = []
    for path in PROJECT_ROOT.rglob("*"):
        if not path.is_file():
            continue
        if set(path.parts) & SKIP_PARTS:
            continue
        if path.suffix in TEXT_SUFFIXES or path.name in {".dockerignore", ".gitignore"}:
            files.append(path)
    return tuple(files)


def test_public_tree_uses_siglum_brand_boundary() -> None:
    public_files = _public_text_files()

    violations: list[str] = []
    for path in public_files:
        text = path.read_text(encoding="utf-8")
        for marker in FORBIDDEN_MARKERS:
            if marker in text:
                violations.append(f"{path.relative_to(PROJECT_ROOT)} contains {marker!r}")

    assert violations == []
