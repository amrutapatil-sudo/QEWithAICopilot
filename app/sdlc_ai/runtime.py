from __future__ import annotations

import concurrent.futures
import hashlib
import json
import math
import os
import subprocess
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from .contracts import ENVELOPE_INPUT_SCHEMA, ENVELOPE_OUTPUT_SCHEMA
from .contracts import STEP_IDS
from .event_store import EventStore
from .guardrails import GuardrailViolation, validate_payload
from .rules import transition_signal
from .specs import AgentSpec, load_agent_specs
from .stages import HANDLERS
from .stages.common import StageContext, StageResult
from .tools import ApprovalRequired, ToolError, ToolRegistry, ToolUnavailable


class RuntimeErrorBase(RuntimeError):
    pass


WORKFLOW_CONFIG_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["workflow_id", "workflow_version", "steps", "parallel_justification",
                 "budgets", "integrations", "testing", "deployment", "git"],
    "properties": {
        "workflow_id": {"type": "string", "minLength": 1},
        "workflow_version": {"type": "string", "minLength": 1},
        "steps": {
            "type": "array", "minItems": 1,
            "items": {
                "oneOf": [
                    {"type": "string", "enum": sorted(STEP_IDS)},
                    {"type": "array", "minItems": 2, "items": {"type": "string", "enum": sorted(STEP_IDS)}},
                ]
            },
        },
        "parallel_justification": {"type": "object", "minProperties": 1},
        "budgets": {
            "type": "object",
            "required": ["max_total_tool_calls", "timeout_seconds", "token_budget",
                         "context_budget_tokens", "max_iterations", "max_retries", "backoff_seconds"],
            "properties": {
                "max_total_tool_calls": {"type": "integer", "minimum": 1},
                "timeout_seconds": {"type": "number", "exclusiveMinimum": 0},
                "token_budget": {"type": "integer", "minimum": 1},
                "context_budget_tokens": {"type": "integer", "minimum": 1},
                "max_iterations": {"type": "integer", "minimum": 1},
                "max_retries": {"type": "integer", "minimum": 0},
                "backoff_seconds": {"type": "number", "minimum": 0},
            },
            "additionalProperties": False,
        },
        "integrations": {
            "type": "object",
            "required": ["codemie_claude_code", "jira", "confluence", "playwright"],
            "properties": {
                "codemie_claude_code": {"type": "string", "enum": ["configured", "unconfigured"]},
                "jira": {"type": "string", "enum": ["configured", "not_found"]},
                "confluence": {"type": "string", "enum": ["configured", "not_found"]},
                "playwright": {"type": "string", "enum": ["optional", "configured"]},
            },
            "additionalProperties": False,
        },
        "testing": {
            "type": "object", "required": ["framework", "base_url"],
            "properties": {
                "framework": {"const": "playwright"},
                "base_url": {
                    "type": ["string", "null"],
                    "pattern": "^http://(127\\.0\\.0\\.1|localhost)(:[0-9]{1,5})?(/.*)?$",
                },
            },
            "additionalProperties": False,
        },
        "deployment": {
            "type": "object", "required": ["enabled", "host", "port", "health_path"],
            "properties": {
                "enabled": {"type": "boolean"},
                "host": {"const": "127.0.0.1"},
                "port": {"type": "integer", "minimum": 1, "maximum": 65535},
                "health_path": {"type": "string", "pattern": "^/"},
            },
            "additionalProperties": False,
        },
        "git": {
            "type": "object",
            "required": ["commit_changes", "push_after_commit", "create_pull_request"],
            "properties": {
                "commit_changes": {"type": "boolean"},
                "push_after_commit": {"type": "boolean"},
                "create_pull_request": {"type": "boolean"},
            },
            "additionalProperties": False,
        },
    },
    "additionalProperties": False,
}


class WorkflowRuntime:
    def __init__(
        self,
        project_root: Path | None = None,
        tool_configurator: Callable[[ToolRegistry], None] | None = None,
    ) -> None:
        self.root = (project_root or Path(__file__).resolve().parents[2]).resolve()
        self.package_dir = self.root / "app" / "sdlc_ai"
        self.run_root = self.package_dir / "reports" / "runs"
        self.config_path = self.package_dir / "config" / "workflow.json"
        self.agents_dir = self.package_dir / "agents"
        self.config = self._load_config()
        self.specs = load_agent_specs(self.agents_dir)
        self.tool_configurator = tool_configurator
        self._step_lock = threading.Lock()
        self._budget_lock = threading.Lock()
        self._next_numbers: dict[str, int] = {}
        self._workflow_tokens: dict[str, int] = {}
        self._agent_tokens: dict[tuple[str, str], int] = {}
        for spec in self.specs.values():
            Draft202012Validator.check_schema(spec.inputs_schema)
            Draft202012Validator.check_schema(spec.outputs_schema)
        self._validate_workflow()

    def start(self, request: str, approved_gates: list[str] | None = None) -> dict[str, Any]:
        validate_payload({"request": request})
        if not request.strip():
            raise RuntimeErrorBase("Request must not be empty.")
        self._validate_requested_gates(approved_gates or [])
        run_id = uuid.uuid4().hex
        trace_id = str(uuid.uuid4())
        run_dir = self.run_root / run_id
        self._workflow_tokens[run_id] = 0
        for folder in ("inputs", "outputs", "artifacts", "logs"):
            (run_dir / folder).mkdir(parents=True, exist_ok=False if folder == "inputs" else True)
        config_bytes = (json.dumps(self.config, indent=2, sort_keys=True) + "\n").encode("utf-8")
        config_ref = self._relative(run_dir / "config_snapshot.json")
        (run_dir / "config_snapshot.json").write_bytes(config_bytes)
        manifest = {
            "workflow_id": self.config["workflow_id"],
            "workflow_version": self.config["workflow_version"],
            "run_id": run_id,
            "trace_id": trace_id,
            "started_at": datetime.now(timezone.utc).isoformat(),
            "project_root": str(self.root),
            "repo_revision": self._repo_revision(),
            "config_snapshot_ref": config_ref,
            "config_sha256": hashlib.sha256(config_bytes).hexdigest(),
            "agent_specs": {
                spec.agent_id: {"path": self._relative(spec.path), "version": spec.version, "sha256": spec.content_hash}
                for spec in self.specs.values()
            },
        }
        self._write_json_new(run_dir / "manifest.json", manifest)
        events = EventStore(run_dir, run_id, trace_id)
        gates = self._all_gates()
        approvals = ApprovalStore(run_dir / "approvals.json", gates, events)
        events.emit("RUN_STARTED", status="started", meta={"workflow_id": self.config["workflow_id"]})
        for gate in approved_gates or []:
            approvals.request(gate, "orchestrator")
            approvals.decide(gate, "approved", "cli")
        for spec in self.specs.values():
            events.emit(
                "AGENT_SPEC_LOADED",
                step_id=spec.agent_id,
                agent_id=spec.agent_id,
                status="ok",
                meta={"md_path": self._relative(spec.path), "content_hash": spec.content_hash, "version": spec.version},
            )
        self._run(run_id, trace_id, run_dir, events, approvals, request)
        return self._summary(run_id, run_dir)

    def resume(self, run_id: str, approved_gates: list[str] | None = None,
               denied_gates: list[str] | None = None) -> dict[str, Any]:
        approved_gates = approved_gates or []
        denied_gates = denied_gates or []
        if set(approved_gates).intersection(denied_gates):
            raise RuntimeErrorBase("A gate cannot be both approved and denied in one resume.")
        self._validate_requested_gates(approved_gates + denied_gates)
        run_dir = self._find_run(run_id)
        manifest = self._read_json(run_dir / "manifest.json")
        run_id = manifest["run_id"]
        trace_id = manifest["trace_id"]
        config_path = run_dir / "config_snapshot.json"
        actual_hash = hashlib.sha256(config_path.read_bytes()).hexdigest()
        if actual_hash != manifest["config_sha256"]:
            raise RuntimeErrorBase("Run config snapshot hash does not match the manifest.")
        expected_specs = manifest["agent_specs"]
        actual_specs = {
            spec.agent_id: {"path": self._relative(spec.path), "version": spec.version, "sha256": spec.content_hash}
            for spec in self.specs.values()
        }
        if expected_specs != actual_specs:
            raise RuntimeErrorBase("Agent specs changed since this run started; resume is blocked.")
        config = self._read_json(config_path)
        self._validate(config, WORKFLOW_CONFIG_SCHEMA, "run config snapshot")
        events = EventStore(run_dir, run_id, trace_id)
        approvals = ApprovalStore(run_dir / "approvals.json", self._all_gates(), events)
        for gate in approved_gates:
            approvals.request(gate, "orchestrator")
            approvals.decide(gate, "approved", "cli")
        for gate in denied_gates:
            approvals.request(gate, "orchestrator")
            approvals.decide(gate, "denied", "cli")
        self.config = config
        self._restore_budget_usage(run_id, run_dir)
        self._run(run_id, trace_id, run_dir, events, approvals, None)
        return self._summary(run_id, run_dir)

    def _run(
        self,
        run_id: str,
        trace_id: str,
        run_dir: Path,
        events: EventStore,
        approvals: "ApprovalStore",
        initial_request: str | None,
    ) -> None:
        deadline = time.monotonic() + float(self.config["budgets"]["timeout_seconds"])
        registry = ToolRegistry(
            self.root, run_dir, run_id, events, self.config,
            approvals.status, lambda gate, agent: approvals.request(gate, agent),
        )
        if self.tool_configurator:
            self.tool_configurator(registry)
        completed = self._completed_steps(run_dir)
        for group in self.config["steps"]:
            group_ids = group if isinstance(group, list) else [group]
            remaining = [step_id for step_id in group_ids if step_id not in completed]
            if not remaining:
                continue
            if time.monotonic() >= deadline:
                events.emit("RUN_FAILED", status="failed", meta={"error_code": "workflow_timeout"})
                return
            if len(remaining) > 1:
                with concurrent.futures.ThreadPoolExecutor(max_workers=len(remaining)) as executor:
                    futures = {
                        executor.submit(
                            self._execute_step, step_id, run_id, trace_id, run_dir,
                            events, approvals, registry, deadline, initial_request,
                        ): step_id for step_id in remaining
                    }
                    results = [future.result() for future in futures]
            else:
                results = [self._execute_step(
                    remaining[0], run_id, trace_id, run_dir, events,
                    approvals, registry, deadline, initial_request,
                )]
            for step_id, status in zip(remaining, results):
                if status == "ok":
                    completed.add(step_id)
                elif status == "needs_approval":
                    return
                else:
                    events.emit(
                        "RUN_FAILED", step_id=step_id, agent_id=step_id, status=status,
                        meta={"error_code": f"step_{status}"},
                    )
                    return
        events.emit("RUN_COMPLETED", status="ok", meta={"completed_steps": sorted(completed)})

    def _execute_step(
        self,
        step_id: str,
        run_id: str,
        trace_id: str,
        run_dir: Path,
        events: EventStore,
        approvals: "ApprovalStore",
        registry: ToolRegistry,
        workflow_deadline: float,
        initial_request: str | None,
    ) -> str:
        spec = self.specs[step_id]
        step_number = self._next_step_number(run_id, run_dir)
        input_ref = self._relative(run_dir / "inputs" / f"step_{step_number:02d}_{step_id}.json")
        output_path = run_dir / "outputs" / f"step_{step_number:02d}_{step_id}.json"
        output_ref = self._relative(output_path)
        prior_outputs = self._handover_refs(step_id, run_dir)
        prior_artifacts = self._prior_artifacts(prior_outputs, run_dir)
        inputs = self._build_inputs(step_id, initial_request, prior_outputs, run_dir)
        relevant_gates = set(spec.approval_gates)
        decisions = {
            "approved_gates": sorted(relevant_gates.intersection(approvals.decided("approved"))),
            "pending_gates": sorted(relevant_gates.intersection(approvals.decided("pending"))),
            "denied_gates": sorted(relevant_gates.intersection(approvals.decided("denied"))),
        }
        constraints = {
            "workflow": self.config["budgets"],
            "agent": spec.budgets,
            "limits": {"state_version": step_number, "max_iterations": 1},
        }
        envelope = {
            "trace_id": trace_id,
            "run_id": run_id,
            "step_id": step_id,
            "state_version": step_number,
            "project_root": str(self.root),
            "config_snapshot_ref": self._relative(run_dir / "config_snapshot.json"),
            "prior_outputs": prior_outputs,
            "prior_artifacts": prior_artifacts,
            "inputs": inputs,
            "decisions": decisions,
            "constraints": constraints,
        }
        events.emit("STEP_STARTED", step_id=step_id, agent_id=step_id, input_ref=input_ref,
                    status="started", meta={"state_version": step_number})
        try:
            validate_payload(envelope)
            self._validate(envelope, ENVELOPE_INPUT_SCHEMA, "input envelope")
            self._validate(envelope["inputs"], spec.inputs_schema, "agent inputs")
        except (ValidationError, GuardrailViolation, RuntimeErrorBase) as error:
            self._write_json_new(run_dir / "inputs" / Path(input_ref).name, envelope)
            events.emit("INPUT_VALIDATION_FAILED", step_id=step_id, agent_id=step_id,
                        input_ref=input_ref, status="failed", meta={"error_code": type(error).__name__})
            failed_output = {
                "trace_id": trace_id,
                "run_id": run_id,
                "step_id": step_id,
                "state_version": step_number,
                "status": "failed",
                "summary": "Input validation failed.",
                "outputs": {"error_code": "input_validation_failed"},
                "artifacts": [],
                "needs_approval": [],
                "warnings": ["Input validation failed; stage was not executed."],
            }
            self._write_json_new(output_path, failed_output)
            self._validate(failed_output, ENVELOPE_OUTPUT_SCHEMA, "output envelope")
            events.emit("OUTPUT_VALIDATION_FAILED", step_id=step_id, agent_id=step_id,
                        input_ref=input_ref, output_ref=output_ref, status="failed",
                        meta={"error_code": "agent_output_not_generated"})
            events.emit("STEP_FAILED", step_id=step_id, agent_id=step_id,
                        input_ref=input_ref, output_ref=output_ref, status="failed",
                        meta={"error_code": "input_validation"})
            return "failed"
        self._write_json_new(run_dir / "inputs" / Path(input_ref).name, envelope)
        events.emit("INPUT_VALIDATION_PASSED", step_id=step_id, agent_id=step_id,
                    input_ref=input_ref, status="ok")
        try:
            context_tokens = self._estimate_context_tokens(envelope, run_dir)
            context_limit = min(
                int(spec.budgets["context_budget_tokens"]),
                int(self.config["budgets"]["context_budget_tokens"]),
            )
            if context_tokens > context_limit:
                raise RuntimeErrorBase("Agent context budget exceeded.")
            self._reserve_budget(run_id, spec, self._estimate_tokens(envelope))
        except RuntimeErrorBase as error:
            return self._persist_failure_output(
                StageResult({"error_code": "budget_exceeded"}, status="failed",
                            warnings=[self._safe_error(error)]),
                spec, trace_id, run_id, step_id, step_number, input_ref,
                output_ref, output_path, events, approvals, error,
            )
        step_deadline = min(workflow_deadline, time.monotonic() + float(spec.budgets["timeout_seconds"]))
        context = StageContext(
            root=self.root,
            run_dir=run_dir,
            step_number=step_number,
            step_id=step_id,
            agent_id=spec.agent_id,
            inputs=inputs,
            prior_outputs=prior_outputs,
            config=self.config,
            load_output=lambda reference: self._load_output_reference(reference, run_dir),
            write_artifact=lambda name, content, artifact_type: registry.invoke(
                spec, "artifacts.write",
                {"name": name, "content": content, "artifact_type": artifact_type},
                workflow_deadline=step_deadline,
            ),
            invoke_tool=lambda name, args: registry.invoke(
                spec, name, args, workflow_deadline=step_deadline,
            ),
            approval=approvals.status,
            tool_available=registry.is_available,
        )
        try:
            if int(spec.budgets.get("max_iterations", 0)) < 1:
                raise RuntimeErrorBase("Agent iteration budget must be at least one.")
            result = HANDLERS[step_id](context)
            if time.monotonic() > step_deadline:
                raise TimeoutError("Agent exceeded its configured timeout.")
            validate_payload(result.outputs)
            self._validate(result.outputs, spec.outputs_schema, "agent outputs")
            self._reserve_budget(run_id, spec, self._estimate_tokens(result.outputs))
            output_envelope = {
                "trace_id": trace_id,
                "run_id": run_id,
                "step_id": step_id,
                "state_version": step_number,
                "status": result.status,
                "summary": self._summary_text(result.outputs, result.status),
                "outputs": result.outputs,
                "artifacts": result.artifacts,
                "needs_approval": self._gates_needed(step_id, approvals, registry),
                "warnings": result.warnings,
            }
            self._validate(output_envelope, ENVELOPE_OUTPUT_SCHEMA, "output envelope")
            self._write_json_new(output_path, output_envelope)
            events.emit("OUTPUT_VALIDATION_PASSED", step_id=step_id, agent_id=step_id,
                        input_ref=input_ref, output_ref=output_ref, status="ok")
            signal = transition_signal(step_id, result.status, result.outputs)
            events.emit(
                "SIGNAL_TRIGGERED", step_id=step_id, agent_id=step_id,
                input_ref=input_ref, output_ref=output_ref, status=signal.action,
                meta={"signal_id": signal.signal_id, "reason": signal.reason},
            )
            if result.status == "needs_approval":
                for gate in output_envelope["needs_approval"]:
                    approvals.request(gate, step_id)
            event_type = "STEP_FAILED" if result.status in {"blocked", "failed"} else "STEP_COMPLETED"
            events.emit(event_type, step_id=step_id, agent_id=step_id,
                        input_ref=input_ref, output_ref=output_ref, status=result.status,
                        meta={"artifact_count": len(result.artifacts), "warning_count": len(result.warnings)})
            return result.status
        except ApprovalRequired as error:
            output = StageResult(
                {"error_code": "approval_required"},
                warnings=[f"Approval required for action: {error.gate_id}"],
                status="needs_approval",
            )
            return self._persist_failure_output(
                output, spec, trace_id, run_id, step_id, step_number, input_ref,
                output_ref, output_path, events, approvals, error,
            )
        except ToolError as error:
            output = StageResult(
                {"error_code": type(error).__name__},
                warnings=[str(error) if isinstance(error, ToolUnavailable) else self._safe_error(error)],
                status="blocked",
            )
            return self._persist_failure_output(
                output, spec, trace_id, run_id, step_id, step_number, input_ref,
                output_ref, output_path, events, approvals, error,
            )
        except Exception as error:
            output = StageResult(
                {"error_code": type(error).__name__},
                warnings=[self._safe_error(error)],
                status="failed",
            )
            return self._persist_failure_output(
                output, spec, trace_id, run_id, step_id, step_number, input_ref,
                output_ref, output_path, events, approvals, error,
            )

    def _persist_failure_output(
        self,
        result: StageResult,
        spec: AgentSpec,
        trace_id: str,
        run_id: str,
        step_id: str,
        step_number: int,
        input_ref: str,
        output_ref: str,
        output_path: Path,
        events: EventStore,
        approvals: "ApprovalStore",
        error: Exception,
    ) -> str:
        try:
            self._validate(result.outputs, spec.outputs_schema, "agent outputs")
            events.emit("OUTPUT_VALIDATION_PASSED", step_id=step_id, agent_id=step_id,
                        input_ref=input_ref, output_ref=output_ref, status="ok")
        except (ValidationError, RuntimeErrorBase):
            events.emit("OUTPUT_VALIDATION_FAILED", step_id=step_id, agent_id=step_id,
                        input_ref=input_ref, output_ref=output_ref, status="failed",
                        meta={"error_code": "failure_output_schema"})
        envelope = {
            "trace_id": trace_id,
            "run_id": run_id,
            "step_id": step_id,
            "state_version": step_number,
            "status": result.status,
            "summary": self._summary_text(result.outputs, result.status),
            "outputs": result.outputs,
            "artifacts": result.artifacts,
            "needs_approval": [error.gate_id] if isinstance(error, ApprovalRequired) else [],
            "warnings": result.warnings,
        }
        try:
            self._validate(envelope, ENVELOPE_OUTPUT_SCHEMA, "output envelope")
        except (ValidationError, RuntimeErrorBase):
            events.emit("OUTPUT_VALIDATION_FAILED", step_id=step_id, agent_id=step_id,
                        input_ref=input_ref, output_ref=output_ref, status="failed",
                        meta={"error_code": "output_envelope_schema"})
        self._write_json_new(output_path, envelope)
        event_type = "STEP_COMPLETED" if result.status == "needs_approval" else "STEP_FAILED"
        events.emit(event_type, step_id=step_id, agent_id=step_id,
                    input_ref=input_ref, output_ref=output_ref, status=result.status,
                    meta={"error_code": type(error).__name__})
        if result.status == "needs_approval":
            for gate in envelope["needs_approval"]:
                approvals.request(gate, step_id)
        return result.status

    @staticmethod
    def _safe_error(error: Exception) -> str:
        if isinstance(error, GuardrailViolation):
            return str(error)
        if isinstance(error, ValidationError):
            return "Agent input or output failed schema validation."
        return f"Stage failed: {type(error).__name__}."

    @staticmethod
    def _summary_text(outputs: dict[str, Any], status: str) -> str:
        if status != "ok":
            return status.replace("_", " ")
        for value in outputs.values():
            if isinstance(value, str) and value:
                return value[:180]
        return "Stage completed."

    def _build_inputs(
        self,
        step_id: str,
        request: str | None,
        refs: list[dict[str, str]],
        run_dir: Path,
    ) -> dict[str, Any]:
        latest = {ref["step_id"]: ref["output_ref"] for ref in refs}
        if step_id == "ANALYZE":
            if request is None:
                raise RuntimeErrorBase("The initial request is unavailable for analysis.")
            return {"request": request}
        if step_id == "PLAN":
            return {"analysis_ref": latest["ANALYZE"]}
        if step_id == "DESIGN":
            return {"analysis_ref": latest["ANALYZE"], "plan_ref": latest["PLAN"]}
        if step_id == "IMPLEMENT":
            return {"design_ref": latest["DESIGN"], "plan_ref": latest["PLAN"]}
        if step_id in {"REVIEW", "TEST"}:
            inputs: dict[str, Any] = {"implementation_ref": latest["IMPLEMENT"]}
            if step_id == "TEST":
                inputs["test_framework"] = self.config["testing"]["framework"]
            return inputs
        if step_id == "BUILD":
            return {"implementation_ref": latest["IMPLEMENT"], "test_ref": latest["TEST"]}
        if step_id == "DEPLOY":
            return {"build_ref": latest["BUILD"]}
        if step_id in {"DOCS", "EVALUATE"}:
            summary = self._run_summary(run_dir)
            return {"run_summary": summary}
        raise RuntimeErrorBase(f"No input builder for step {step_id}.")

    def _handover_refs(self, step_id: str, run_dir: Path) -> list[dict[str, str]]:
        requirements = {
            "ANALYZE": [],
            "PLAN": ["ANALYZE"],
            "DESIGN": ["ANALYZE", "PLAN"],
            "IMPLEMENT": ["ANALYZE", "PLAN", "DESIGN"],
            "REVIEW": ["IMPLEMENT"],
            "TEST": ["IMPLEMENT"],
            "BUILD": ["IMPLEMENT", "REVIEW", "TEST"],
            "DEPLOY": ["BUILD"],
            "DOCS": ["ANALYZE", "PLAN", "DESIGN", "IMPLEMENT", "REVIEW", "TEST", "BUILD", "DEPLOY"],
            "EVALUATE": ["ANALYZE", "PLAN", "DESIGN", "IMPLEMENT", "REVIEW", "TEST", "BUILD", "DEPLOY", "DOCS"],
        }
        outputs = self._latest_outputs(run_dir)
        return [
            {"step_id": required, "output_ref": outputs[required][0]}
            for required in requirements[step_id] if required in outputs
        ]

    def _prior_artifacts(self, refs: list[dict[str, str]], run_dir: Path) -> list[dict[str, str]]:
        artifacts: list[dict[str, str]] = []
        for ref in refs:
            output = self._load_output_reference(ref["output_ref"], run_dir)
            for artifact in output.get("artifacts", []):
                entry = {"type": artifact["type"], "path": artifact["path"]}
                if entry not in artifacts:
                    artifacts.append(entry)
        return artifacts

    def _load_output_reference(self, reference: str, run_dir: Path) -> dict[str, Any]:
        path = (self.root / reference).resolve()
        output_root = (run_dir / "outputs").resolve()
        artifact_root = (run_dir / "artifacts").resolve()
        if not (path.is_relative_to(output_root) or path.is_relative_to(artifact_root)):
            raise RuntimeErrorBase("Handover reference points outside this run.")
        value = self._read_json(path)
        validate_payload(value)
        return value

    def _latest_outputs(self, run_dir: Path) -> dict[str, tuple[str, dict[str, Any]]]:
        found: dict[str, tuple[str, dict[str, Any]]] = {}
        paths = list((run_dir / "outputs").glob("step_*.json"))
        for path in sorted(paths, key=lambda item: int(self._read_json(item)["state_version"])):
            output = self._read_json(path)
            if output.get("status") in {"ok", "needs_approval"}:
                found[output["step_id"]] = (self._relative(path), output)
        return found

    def _completed_steps(self, run_dir: Path) -> set[str]:
        return {
            step_id for step_id, (_reference, output) in self._latest_outputs(run_dir).items()
            if output["status"] == "ok"
        }

    def _next_step_number(self, run_id: str, run_dir: Path) -> int:
        with self._step_lock:
            if run_id not in self._next_numbers:
                existing = list((run_dir / "inputs").glob("step_*.json"))
                self._next_numbers[run_id] = len(existing) + 1
            number = self._next_numbers[run_id]
            self._next_numbers[run_id] += 1
            return number

    def _gates_needed(
        self, step_id: str, approvals: "ApprovalStore", registry: ToolRegistry,
    ) -> list[str]:
        gates = {
            "IMPLEMENT": ["code_changes"],
            "DEPLOY": ["local_deploy"],
            "DOCS": ["confluence_publish"] if (
                self.config["integrations"].get("confluence") == "configured"
                and registry.is_available("docs.publish_confluence")
            ) else [],
        }.get(step_id, [])
        return [gate for gate in gates if approvals.status(gate) != "approved"]

    def _run_summary(self, run_dir: Path) -> str:
        summaries = []
        for path in sorted((run_dir / "outputs").glob("step_*.json")):
            output = self._read_json(path)
            summaries.append(f"{output['step_id']}: {output['status']}")
        return "; ".join(summaries) or "No steps have completed."

    def _summary(self, run_id: str, run_dir: Path) -> dict[str, Any]:
        outputs = []
        for path in sorted((run_dir / "outputs").glob("step_*.json")):
            output = self._read_json(path)
            outputs.append({
                "step_id": output["step_id"],
                "status": output["status"],
                "output_ref": self._relative(path),
            })
        events = self._read_events(run_dir)
        if any(event.get("event_type") == "RUN_COMPLETED" for event in events):
            state = "completed"
        elif any(event.get("event_type") == "RUN_FAILED" and event.get("status") == "blocked" for event in events):
            state = "blocked"
        elif any(item["status"] == "needs_approval" for item in outputs):
            latest = {}
            for path in sorted(
                (run_dir / "outputs").glob("step_*.json"),
                key=lambda item: int(self._read_json(item)["state_version"]),
            ):
                output = self._read_json(path)
                latest[output["step_id"]] = output["status"]
            state = "paused" if "needs_approval" in latest.values() else "failed"
        else:
            state = "failed"
        return {"run_id": run_id, "status": state, "outputs": outputs}

    def _load_config(self) -> dict[str, Any]:
        try:
            config = json.loads(self.config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise RuntimeErrorBase(f"Cannot load workflow configuration: {type(error).__name__}") from error
        required = {"workflow_id", "workflow_version", "steps", "budgets", "integrations", "testing", "deployment", "git"}
        if required - config.keys():
            raise RuntimeErrorBase("Workflow configuration is missing required fields.")
        self._validate(config, WORKFLOW_CONFIG_SCHEMA, "workflow configuration")
        return config

    def _validate_workflow(self) -> None:
        stages = set(HANDLERS)
        visited: set[str] = set()
        for group in self.config["steps"]:
            step_ids = group if isinstance(group, list) else [group]
            if not step_ids or any(step not in stages for step in step_ids):
                raise RuntimeErrorBase("Workflow references an unknown stage.")
            if len(step_ids) > 1 and set(step_ids) != {"REVIEW", "TEST"}:
                raise RuntimeErrorBase("Only REVIEW and TEST may run in parallel.")
            if visited.intersection(step_ids):
                raise RuntimeErrorBase("Workflow stages must not be repeated in its graph.")
            visited.update(step_ids)
        if visited != stages:
            raise RuntimeErrorBase("Workflow graph must route every stage exactly once.")
        if "orchestrator" not in self.specs:
            raise RuntimeErrorBase("The Markdown orchestrator spec is required.")

    def _all_gates(self) -> list[str]:
        return sorted({gate for spec in self.specs.values() for gate in spec.approval_gates})

    def _validate_requested_gates(self, gate_ids: list[str]) -> None:
        unknown = set(gate_ids) - set(self._all_gates())
        if unknown:
            raise RuntimeErrorBase(f"Unknown approval gate: {sorted(unknown)[0]}")

    def _repo_revision(self) -> str:
        try:
            result = subprocess.run(
                ["git", "rev-parse", "--verify", "HEAD"],
                cwd=self.root, capture_output=True, text=True, timeout=3, check=False,
            )
            return result.stdout.strip() if result.returncode == 0 else "uncommitted"
        except (OSError, subprocess.TimeoutExpired):
            return "unavailable"

    def _find_run(self, run_id: str) -> Path:
        if not run_id or any(character not in "0123456789abcdef-" for character in run_id.lower()):
            raise RuntimeErrorBase("Invalid run ID.")
        path = (self.run_root / run_id).resolve()
        if not path.is_relative_to(self.run_root.resolve()) or not (path / "manifest.json").is_file():
            raise RuntimeErrorBase("Run was not found.")
        if any(event.get("event_type") == "RUN_COMPLETED" for event in self._read_events(path)):
            raise RuntimeErrorBase("Run is already completed.")
        return path

    @staticmethod
    def _validate(value: Any, schema: dict[str, Any], label: str) -> None:
        try:
            Draft202012Validator(schema).validate(value)
        except ValidationError as error:
            raise RuntimeErrorBase(f"{label} failed JSON Schema validation at {list(error.absolute_path)}.") from error

    @staticmethod
    def _estimate_tokens(value: Any) -> int:
        encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return max(1, math.ceil(len(encoded) / 4))

    def _estimate_context_tokens(self, envelope: dict[str, Any], run_dir: Path) -> int:
        expanded = []
        for reference in envelope["prior_outputs"]:
            expanded.append(self._load_output_reference(reference["output_ref"], run_dir))
        return self._estimate_tokens({"envelope": envelope, "referenced_outputs": expanded})

    def _reserve_budget(self, run_id: str, spec: AgentSpec, tokens: int) -> None:
        with self._budget_lock:
            agent_key = (run_id, spec.agent_id)
            agent_used = self._agent_tokens.get(agent_key, 0)
            workflow_used = self._workflow_tokens.get(run_id, 0)
            if agent_used + tokens > int(spec.budgets["token_budget"]):
                raise RuntimeErrorBase(f"{spec.agent_id} token budget exceeded.")
            if workflow_used + tokens > int(self.config["budgets"]["token_budget"]):
                raise RuntimeErrorBase("Workflow token budget exceeded.")
            self._agent_tokens[agent_key] = agent_used + tokens
            self._workflow_tokens[run_id] = workflow_used + tokens

    def _restore_budget_usage(self, run_id: str, run_dir: Path) -> None:
        total = 0
        per_agent: dict[str, int] = {}
        for folder in ("inputs", "outputs"):
            for path in (run_dir / folder).glob("step_*.json"):
                value = self._read_json(path)
                tokens = self._estimate_tokens(value)
                total += tokens
                agent_id = value.get("step_id")
                if agent_id:
                    per_agent[agent_id] = per_agent.get(agent_id, 0) + tokens
        self._workflow_tokens[run_id] = total
        for agent_id, tokens in per_agent.items():
            self._agent_tokens[(run_id, agent_id)] = tokens

    @staticmethod
    def _write_json_new(path: Path, value: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8", newline="\n") as output_file:
            json.dump(value, output_file, indent=2, sort_keys=True, ensure_ascii=True)
            output_file.write("\n")

    @staticmethod
    def _read_json(path: Path) -> dict[str, Any]:
        return json.loads(path.read_text(encoding="utf-8"))

    @staticmethod
    def _read_events(run_dir: Path) -> list[dict[str, Any]]:
        path = run_dir / "events.jsonl"
        if not path.exists():
            return []
        with path.open("r", encoding="utf-8") as event_file:
            return [json.loads(line) for line in event_file if line.strip()]

    def _relative(self, path: Path) -> str:
        return path.resolve().relative_to(self.root).as_posix()


class ApprovalStore:
    def __init__(self, path: Path, gates: list[str], events: EventStore) -> None:
        self.path = path
        self.events = events
        self._lock = threading.Lock()
        if path.exists():
            self.data = json.loads(path.read_text(encoding="utf-8"))
        else:
            self.data = {
                "gates": {gate: {"status": "pending", "updated_at": None} for gate in gates}
            }
            self._persist()

    def status(self, gate_id: str) -> str:
        return self.data["gates"].get(gate_id, {}).get("status", "pending")

    def decided(self, status: str) -> list[str]:
        return sorted(
            gate_id for gate_id, state in self.data["gates"].items()
            if state["status"] == status
        )

    def request(self, gate_id: str, agent_id: str) -> None:
        with self._lock:
            if gate_id not in self.data["gates"]:
                raise RuntimeErrorBase(f"Unknown approval gate: {gate_id}")
            if self.data["gates"][gate_id]["status"] == "pending":
                self.events.emit(
                    "APPROVAL_REQUESTED", step_id=agent_id, agent_id=agent_id, status="pending",
                    meta={"gate_id": gate_id},
                )

    def decide(self, gate_id: str, status: str, actor: str) -> None:
        if status not in {"approved", "denied"}:
            raise RuntimeErrorBase("Approval decision must be approved or denied.")
        with self._lock:
            if gate_id not in self.data["gates"]:
                raise RuntimeErrorBase(f"Unknown approval gate: {gate_id}")
            current = self.data["gates"][gate_id]["status"]
            if current != "pending" and current != status:
                raise RuntimeErrorBase(f"Approval gate {gate_id} already has a {current} decision.")
            self.data["gates"][gate_id] = {
                "status": status,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            self._persist()
            self.events.emit(
                "APPROVAL_GRANTED" if status == "approved" else "APPROVAL_DENIED",
                step_id="RUN", agent_id="orchestrator", status=status,
                meta={"gate_id": gate_id, "actor": actor},
            )

    def _persist(self) -> None:
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(temporary, self.path)
