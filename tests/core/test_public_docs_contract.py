from __future__ import annotations

from pathlib import Path
from typing import Final


PROJECT_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
README_EN: Final[Path] = PROJECT_ROOT / "README.md"
README_KO: Final[Path] = PROJECT_ROOT / "README.ko.md"
CONNECTING: Final[Path] = PROJECT_ROOT / "CONNECTING.md"
SECURITY: Final[Path] = PROJECT_ROOT / "SECURITY.md"
CHANGELOG: Final[Path] = PROJECT_ROOT / "CHANGELOG.md"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_readmes_carry_siglum_control_plane_facts() -> None:
    en = _read(README_EN)
    ko = _read(README_KO)

    assert "# Siglum" in en
    assert "# Siglum" in ko
    assert "siglum --version" in en
    assert "siglum status" in en
    assert "## The Four Gates" in en
    assert "final-action receipt contract" in en.lower()
    assert "Honest boundary" in en
    assert "## 네 개의 관문" in ko
    assert "최종 행동-영수증 계약" in ko
    assert "정직한 경계" in ko
    assert "CONNECTING.md" in en and "SECURITY.md" in en and "README.ko.md" in en
    assert "CONNECTING.md" in ko and "SECURITY.md" in ko and "README.md" in ko


def test_connecting_security_and_changelog_use_siglum_contracts() -> None:
    connecting = _read(CONNECTING)
    security = _read(SECURITY)
    changelog = _read(CHANGELOG)

    assert "siglum connect hermes --check" in connecting
    assert "siglum pair --approve" in connecting
    assert "/siglum/decide" in security
    assert "x-siglum-" in security
    assert "SIGLUM_SECRET_" in security
    assert "v1.0.0-alpha Boundary" in security
    assert "1.0.0a15" in changelog
