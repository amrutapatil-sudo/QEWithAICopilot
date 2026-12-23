from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Signal:
    signal_id: str
    step_id: str
    action: str
    reason: str


def transition_signal(step_id: str, status: str, outputs: dict[str, Any]) -> Signal:
    if status == "needs_approval":
        return Signal("APPROVAL_REQUIRED", step_id, "pause", "An approval gate is pending.")
    if status == "blocked":
        return Signal("STEP_BLOCKED", step_id, "stop", "A required tool or integration is unavailable.")
    if status == "failed":
        return Signal("STEP_FAILED", step_id, "stop", "The stage did not complete successfully.")
    if step_id == "TEST" and outputs.get("test_status") != "passed":
        return Signal("TESTS_NOT_PASSED", step_id, "continue_with_warning", "Test execution did not pass.")
    return Signal("STEP_READY", step_id, "continue", "Stage output is ready for its dependents.")


def require_deployable(test_status: str, blocking_findings: int) -> bool:
    return test_status == "passed" and blocking_findings == 0
