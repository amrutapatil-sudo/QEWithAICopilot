from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable


@dataclass
class StageResult:
    outputs: dict[str, Any]
    artifacts: list[dict[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    status: str = "ok"


@dataclass
class StageContext:
    root: Path
    run_dir: Path
    step_number: int
    step_id: str
    agent_id: str
    inputs: dict[str, Any]
    prior_outputs: list[dict[str, str]]
    config: dict[str, Any]
    load_output: Callable[[str], dict[str, Any]]
    write_artifact: Callable[[str, str, str], dict[str, str]]
    invoke_tool: Callable[[str, dict[str, Any]], Any]
    approval: Callable[[str], str]
    tool_available: Callable[[str], bool]

    def previous(self, step_id: str) -> dict[str, Any]:
        for ref in reversed(self.prior_outputs):
            if ref["step_id"] == step_id:
                return self.load_output(ref["output_ref"])
        raise ValueError(f"Required prior output is missing: {step_id}")

    def artifact(self, name: str, content: str, artifact_type: str = "document") -> dict[str, str]:
        return self.write_artifact(name, content, artifact_type)
