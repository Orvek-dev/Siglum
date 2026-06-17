from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from pydantic import JsonValue

_REQUIRED: Final = (
    "red_green_tests_captured",
    "manual_qa_evidence_captured",
    "independent_review_approved",
    "full_suite_green",
    "ruff_clean",
    "editable_install_smoke",
    "git_push_complete",
)

_BLOCK_REASON_SUFFIXES: Final = (
    "_captured",
    "_approved",
    "_green",
    "_clean",
    "_smoke",
    "_complete",
)


@dataclass(frozen=True, slots=True)
class UlwAReleaseStatus:
    target_version: str
    blocked_reasons: tuple[str, ...]
    release_gate_ready: bool

    def to_payload(self) -> dict[str, JsonValue]:
        return {
            "target_version": self.target_version,
            "decision": "report" if self.release_gate_ready else "blocked",
            "release_gate_ready": self.release_gate_ready,
            "required_checkpoint_evidence": list(_REQUIRED),
            "blocked_reasons": list(self.blocked_reasons),
            "soak_24h_required": False,
            "soak_24h_passed": False,
            "soak_boundary": "24h soak remains a separate post-ULW-A dogfood gate",
            "live_production_claimed": False,
        }


def build_ulw_a_release_status(
    *,
    target_version: str,
    red_green: bool = False,
    manual_qa: bool = False,
    independent_review: bool = False,
    full_suite: bool = False,
    ruff: bool = False,
    editable_install: bool = False,
    git_push: bool = False,
) -> UlwAReleaseStatus:
    evidence = {
        "red_green_tests_captured": red_green,
        "manual_qa_evidence_captured": manual_qa,
        "independent_review_approved": independent_review,
        "full_suite_green": full_suite,
        "ruff_clean": ruff,
        "editable_install_smoke": editable_install,
        "git_push_complete": git_push,
    }
    blocked = tuple(
        "{0}_required".format(_checkpoint_name(name))
        for name, ok in evidence.items()
        if not ok
    )
    return UlwAReleaseStatus(
        target_version=target_version,
        blocked_reasons=blocked,
        release_gate_ready=not blocked,
    )


def _checkpoint_name(name: str) -> str:
    checkpoint = name
    for suffix in _BLOCK_REASON_SUFFIXES:
        checkpoint = checkpoint.removesuffix(suffix)
    return checkpoint
