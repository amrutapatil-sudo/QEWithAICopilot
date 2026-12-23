from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class SpecError(ValueError):
    pass


@dataclass(frozen=True)
class AgentSpec:
    agent_id: str
    version: str
    purpose: str
    responsibilities: list[str]
    inputs_schema: dict[str, Any]
    outputs_schema: dict[str, Any]
    allowed_tools: list[str]
    budgets: dict[str, Any]
    approval_gates: list[str]
    handover_in: list[str]
    handover_out: list[str]
    procedure: list[str]
    definition_of_done: list[str]
    path: Path
    content_hash: str


_JSON_BLOCK = re.compile(r"```agent-spec-json\s*(\{.*?\})\s*```", re.S)
_REQUIRED = {
    "agent_id", "version", "purpose", "responsibilities", "inputs_schema",
    "outputs_schema", "allowed_tools", "budgets", "approval_gates",
    "clean_handover_in", "clean_handover_out", "procedure",
    "definition_of_done",
}


def load_agent_spec(path: Path) -> AgentSpec:
    content = path.read_text(encoding="utf-8")
    match = _JSON_BLOCK.search(content)
    if not match:
        raise SpecError(f"Agent spec has no machine-readable JSON block: {path.name}")
    try:
        raw = json.loads(match.group(1))
    except json.JSONDecodeError as error:
        raise SpecError(f"Invalid JSON in agent spec {path.name}: {error.msg}") from error
    missing = _REQUIRED - raw.keys()
    if missing:
        raise SpecError(f"Agent spec {path.name} missing fields: {', '.join(sorted(missing))}")
    return AgentSpec(
        agent_id=raw["agent_id"],
        version=raw["version"],
        purpose=raw["purpose"],
        responsibilities=raw["responsibilities"],
        inputs_schema=raw["inputs_schema"],
        outputs_schema=raw["outputs_schema"],
        allowed_tools=raw["allowed_tools"],
        budgets=raw["budgets"],
        approval_gates=raw["approval_gates"],
        handover_in=raw["clean_handover_in"],
        handover_out=raw["clean_handover_out"],
        procedure=raw["procedure"],
        definition_of_done=raw["definition_of_done"],
        path=path,
        content_hash=hashlib.sha256(content.encode("utf-8")).hexdigest(),
    )


def load_agent_specs(agents_dir: Path) -> dict[str, AgentSpec]:
    specs: dict[str, AgentSpec] = {}
    for path in sorted(agents_dir.glob("*.md")):
        spec = load_agent_spec(path)
        if spec.agent_id in specs:
            raise SpecError(f"Duplicate agent_id: {spec.agent_id}")
        specs[spec.agent_id] = spec
    if not specs:
        raise SpecError(f"No Markdown agent specs found in {agents_dir}")
    return specs
