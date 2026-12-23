from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from jsonschema import Draft202012Validator, ValidationError

from .event_store import EventStore
from .guardrails import GuardrailViolation, validate_payload
from .specs import AgentSpec
from .artifact_builder import create_archive


class ToolError(RuntimeError):
    pass


class ToolUnavailable(ToolError):
    pass


class RetryableToolError(ToolError):
    pass


class ApprovalRequired(ToolError):
    def __init__(self, gate_id: str) -> None:
        super().__init__(f"Approval required: {gate_id}")
        self.gate_id = gate_id


ToolFunction = Callable[[dict[str, Any], float], dict[str, Any]]
REQUIRED_APPROVALS = {
    "codemie.claude_code": "code_changes",
    "git.commit": "git_commit",
    "git.push": "git_push",
    "git.create_pull_request": "pull_request",
    "dependencies.change": "dependency_changes",
    "jira.create": "jira_create",
    "docs.publish_confluence": "confluence_publish",
    "deploy.local": "local_deploy",
}


@dataclass(frozen=True)
class ToolDefinition:
    function: ToolFunction
    timeout_seconds: float
    inputs_schema: dict[str, Any]
    outputs_schema: dict[str, Any]
    retries: int = 0
    backoff_seconds: float = 0
    retryable: bool = False
    approval_gate: str | None = None


class ToolRegistry:
    def __init__(
        self,
        root: Path,
        run_dir: Path,
        run_id: str,
        events: EventStore,
        config: dict[str, Any],
        approval_status: Callable[[str], str],
        approval_requested: Callable[[str, str], None],
    ) -> None:
        self.root = root.resolve()
        self.run_dir = run_dir.resolve()
        self.run_id = run_id
        self.events = events
        self.config = config
        self.approval_status = approval_status
        self.approval_requested = approval_requested
        self.definitions: dict[str, ToolDefinition] = {}
        self.unavailable_tools: set[str] = set()
        self.calls_by_agent: dict[str, int] = {}
        self.total_calls = 0
        self._counter_lock = threading.Lock()
        self._register_builtins()

    def register(
        self,
        name: str,
        function: ToolFunction,
        *,
        timeout_seconds: float,
        inputs_schema: dict[str, Any],
        outputs_schema: dict[str, Any],
        retries: int = 0,
        backoff_seconds: float = 0,
        retryable: bool = False,
        approval_gate: str | None = None,
    ) -> None:
        if name in self.definitions and name not in self.unavailable_tools:
            raise ValueError(f"Tool is already registered: {name}")
        self.definitions.pop(name, None)
        required_gate = REQUIRED_APPROVALS.get(name)
        if required_gate and approval_gate not in {None, required_gate}:
            raise ValueError(f"{name} must use approval gate {required_gate}.")
        approval_gate = required_gate or approval_gate
        Draft202012Validator.check_schema(inputs_schema)
        Draft202012Validator.check_schema(outputs_schema)
        self.definitions[name] = ToolDefinition(
            function=function, timeout_seconds=timeout_seconds,
            inputs_schema=inputs_schema, outputs_schema=outputs_schema, retries=retries,
            backoff_seconds=backoff_seconds, retryable=retryable,
            approval_gate=approval_gate,
        )
        self.unavailable_tools.discard(name)

    def _register_builtins(self) -> None:
        object_schema = {"type": "object"}
        self.register(
            "artifacts.write", self._write_artifact, timeout_seconds=10,
            inputs_schema={
                "type": "object", "required": ["name", "content", "artifact_type"],
                "properties": {"name": {"type": "string"}, "content": {"type": "string"},
                               "artifact_type": {"type": "string"}},
                "additionalProperties": False,
            },
            outputs_schema={
                "type": "object", "required": ["type", "path", "summary"],
                "properties": {"type": {"type": "string"}, "path": {"type": "string"},
                               "summary": {"type": "string"}},
                "additionalProperties": False,
            },
        )
        self.register(
            "build.archive", self._build_archive, timeout_seconds=120,
            inputs_schema={"type": "object", "maxProperties": 0},
            outputs_schema={
                "type": "object", "required": ["path", "sha256"],
                "properties": {"path": {"type": "string"}, "sha256": {"type": "string"}},
                "additionalProperties": False,
            },
        )
        self.register(
            "playwright.run", self._run_playwright, timeout_seconds=900,
            inputs_schema={
                "type": "object", "required": ["test_path", "base_url"],
                "properties": {"test_path": {"type": "string"}, "base_url": {"type": "string"}},
                "additionalProperties": False,
            },
            outputs_schema={
                "type": "object", "required": ["returncode"],
                "properties": {"returncode": {"type": "integer"}},
                "additionalProperties": False,
            },
        )
        self.register(
            "pytest.run", self._run_runtime_tests, timeout_seconds=600,
            inputs_schema={
                "type": "object", "required": ["test_path"],
                "properties": {"test_path": {"const": "app/sdlc_ai/tests"}},
                "additionalProperties": False,
            },
            outputs_schema={
                "type": "object", "required": ["returncode", "summary"],
                "properties": {"returncode": {"type": "integer"},
                               "summary": {"type": "string", "maxLength": 300}},
                "additionalProperties": False,
            },
        )
        self.register(
            "workspace.read_changed_files", self._read_changed_files, timeout_seconds=10,
            inputs_schema={
                "type": "object", "required": ["paths"],
                "properties": {"paths": {"type": "array", "minItems": 1, "maxItems": 5,
                                         "items": {"type": "string"}}},
                "additionalProperties": False,
            },
            outputs_schema={
                "type": "object", "required": ["files"],
                "properties": {
                    "files": {
                        "type": "array", "maxItems": 5,
                        "items": {
                            "type": "object", "required": ["path", "content"],
                            "properties": {
                                "path": {"type": "string"},
                                "content": {"type": "string", "maxLength": 10000},
                            },
                            "additionalProperties": False,
                        },
                    }
                },
                "additionalProperties": False,
            },
        )
        self.register(
            "deploy.local", self._deploy_local, timeout_seconds=30, approval_gate="local_deploy",
            inputs_schema={
                "type": "object", "required": ["artifact_ref", "host", "port", "health_path"],
                "properties": {"artifact_ref": {"type": "string"}, "host": {"type": "string"},
                               "port": {"type": "integer"}, "health_path": {"type": "string"}},
                "additionalProperties": False,
            },
            outputs_schema={
                "type": "object", "required": ["deployment_ref"],
                "properties": {"deployment_ref": {"type": "string"}},
                "additionalProperties": False,
            },
        )
        self.register(
            "git.commit", self._git_commit, timeout_seconds=120, approval_gate="git_commit",
            inputs_schema={
                "type": "object", "required": ["paths", "message"],
                "properties": {"paths": {"type": "array", "items": {"type": "string"}},
                               "message": {"type": "string"}},
                "additionalProperties": False,
            },
            outputs_schema={
                "type": "object", "required": ["committed"],
                "properties": {"committed": {"type": "boolean"}},
                "additionalProperties": False,
            },
        )
        self.register(
            "git.push", self._git_push, timeout_seconds=300, approval_gate="git_push",
            inputs_schema={
                "type": "object", "required": ["remote"],
                "properties": {"remote": {"type": "string"}},
                "additionalProperties": False,
            },
            outputs_schema={
                "type": "object", "required": ["pushed", "branch"],
                "properties": {"pushed": {"type": "boolean"}, "branch": {"type": "string"}},
                "additionalProperties": False,
            },
        )
        self._register_unavailable(
            "git.create_pull_request", "Pull-request adapter is not configured.", "pull_request",
            object_schema, object_schema,
        )
        self._register_unavailable(
            "dependencies.change", "Dependency-change adapter is not configured.", "dependency_changes",
            object_schema, object_schema,
        )
        self._register_unavailable("jira.create", "Jira adapter is not registered in this runtime.",
                                   "jira_create", object_schema, object_schema)
        self._register_unavailable(
            "docs.publish_confluence", "Confluence adapter is not registered in this runtime.",
            "confluence_publish", object_schema, object_schema,
        )
        # Codemie's CLI contract is environment-specific; never substitute a direct Claude CLI call.
        self._register_unavailable("codemie.claude_code", "Codemie Claude Code adapter is not configured.",
                                   None, object_schema, object_schema)

    def _register_unavailable(
        self, name: str, message: str, approval_gate: str | None,
        inputs_schema: dict[str, Any], outputs_schema: dict[str, Any],
    ) -> None:
        def unavailable(_arguments: dict[str, Any], _timeout: float) -> dict[str, Any]:
            raise ToolUnavailable(message)
        self.register(
            name, unavailable, timeout_seconds=1, approval_gate=approval_gate,
            inputs_schema=inputs_schema, outputs_schema=outputs_schema,
        )
        self.unavailable_tools.add(name)

    def is_available(self, name: str) -> bool:
        return name in self.definitions and name not in self.unavailable_tools

    def invoke(
        self,
        spec: AgentSpec,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        workflow_deadline: float,
    ) -> dict[str, Any]:
        call_id = str(uuid.uuid4())
        with self._counter_lock:
            self.total_calls += 1
            self.calls_by_agent[spec.agent_id] = self.calls_by_agent.get(spec.agent_id, 0) + 1
            agent_calls = self.calls_by_agent[spec.agent_id]
            total_calls = self.total_calls
        allowed = tool_name in spec.allowed_tools
        max_agent_calls = int(spec.budgets["max_tool_calls"])
        max_total_calls = int(self.config["budgets"]["max_total_tool_calls"])
        definition = self.definitions.get(tool_name)
        denial: str | None = None
        if not allowed:
            denial = "tool_not_in_agent_allowlist"
        elif agent_calls > max_agent_calls:
            denial = "agent_tool_call_budget_exceeded"
        elif total_calls > max_total_calls:
            denial = "workflow_tool_call_budget_exceeded"
        elif definition is None:
            denial = "tool_not_registered"

        if denial:
            self._record_tool(spec, call_id, tool_name, "denied", 0, denial, arguments)
            self.events.emit(
                "TOOL_CALL_STARTED", step_id=spec.agent_id, agent_id=spec.agent_id,
                status="denied", meta={"tool_id": tool_name, "denial": denial, "call_id": call_id},
            )
            self.events.emit(
                "TOOL_CALL_FINISHED", step_id=spec.agent_id, agent_id=spec.agent_id,
                status="denied", meta={"tool_id": tool_name, "denial": denial, "call_id": call_id},
            )
            raise ToolError(f"Tool call denied: {denial}")

        if definition is None:
            raise ToolError("Tool registration disappeared during dispatch.")
        if tool_name in self.unavailable_tools:
            self._record_tool(spec, call_id, tool_name, "unavailable", 0, "adapter_not_configured", arguments)
            self.events.emit(
                "TOOL_CALL_STARTED", step_id=spec.agent_id, agent_id=spec.agent_id,
                status="unavailable", meta={"tool_id": tool_name, "call_id": call_id},
            )
            self.events.emit(
                "TOOL_CALL_FINISHED", step_id=spec.agent_id, agent_id=spec.agent_id,
                status="failed", meta={"tool_id": tool_name, "call_id": call_id, "error_code": "adapter_not_configured"},
            )
            raise ToolUnavailable(f"{tool_name} adapter is not configured.")
        try:
            validate_payload(arguments)
            Draft202012Validator(definition.inputs_schema).validate(arguments)
        except (GuardrailViolation, ValidationError):
            self._record_tool(spec, call_id, tool_name, "failed", 0, "input_validation", arguments)
            self.events.emit(
                "TOOL_CALL_STARTED", step_id=spec.agent_id, agent_id=spec.agent_id,
                status="failed", meta={"tool_id": tool_name, "call_id": call_id},
            )
            self.events.emit(
                "TOOL_CALL_FINISHED", step_id=spec.agent_id, agent_id=spec.agent_id,
                status="failed", meta={"tool_id": tool_name, "call_id": call_id,
                                       "error_code": "input_validation"},
            )
            raise ToolError(f"Tool {tool_name} input validation failed.")
        if definition.approval_gate:
            gate = definition.approval_gate
            approval = self.approval_status(gate)
            if approval == "denied":
                self._record_tool(spec, call_id, tool_name, "denied", 0, gate, arguments)
                self.events.emit(
                    "TOOL_CALL_STARTED", step_id=spec.agent_id, agent_id=spec.agent_id,
                    status="denied", meta={"tool_id": tool_name, "call_id": call_id, "gate_id": gate},
                )
                self.events.emit(
                    "TOOL_CALL_FINISHED", step_id=spec.agent_id, agent_id=spec.agent_id,
                    status="denied", meta={"tool_id": tool_name, "call_id": call_id, "gate_id": gate},
                )
                raise ToolError(f"Approval denied: {gate}")
            if approval != "approved":
                self.approval_requested(gate, spec.agent_id)
                self._record_tool(spec, call_id, tool_name, "needs_approval", 0, gate, arguments)
                self.events.emit(
                    "TOOL_CALL_STARTED", step_id=spec.agent_id, agent_id=spec.agent_id,
                    status="needs_approval", meta={"tool_id": tool_name, "call_id": call_id},
                )
                self.events.emit(
                    "TOOL_CALL_FINISHED", step_id=spec.agent_id, agent_id=spec.agent_id,
                    status="needs_approval", meta={"tool_id": tool_name, "call_id": call_id},
                )
                raise ApprovalRequired(gate)

        remaining = workflow_deadline - time.monotonic()
        if remaining <= 0:
            raise ToolError("Workflow time budget exceeded.")
        timeout = min(float(spec.budgets["timeout_seconds"]), definition.timeout_seconds, remaining)
        max_retries = min(
            int(spec.budgets.get("retries", 0)),
            int(self.config["budgets"].get("max_retries", 0)),
            definition.retries,
        ) if definition.retryable else 0
        last_error: Exception | None = None
        for attempt in range(max_retries + 1):
            started = time.monotonic()
            self.events.emit(
                "TOOL_CALL_STARTED", step_id=spec.agent_id, agent_id=spec.agent_id,
                status="started", meta={"tool_id": tool_name, "call_id": call_id, "attempt": attempt + 1},
            )
            try:
                result = definition.function(arguments, timeout)
                elapsed = time.monotonic() - started
                if elapsed > timeout:
                    raise TimeoutError("Tool exceeded its configured timeout.")
                validate_payload(result)
                Draft202012Validator(definition.outputs_schema).validate(result)
                self._record_tool(spec, call_id, tool_name, "ok", elapsed, None, arguments)
                self.events.emit(
                    "TOOL_CALL_FINISHED", step_id=spec.agent_id, agent_id=spec.agent_id,
                    status="ok", meta={"tool_id": tool_name, "call_id": call_id, "duration_ms": round(elapsed * 1000)},
                )
                return result
            except Exception as error:
                elapsed = time.monotonic() - started
                last_error = error
                code = "timeout" if isinstance(error, TimeoutError) else type(error).__name__
                self._record_tool(spec, call_id, tool_name, "failed", elapsed, code, arguments)
                self.events.emit(
                    "TOOL_CALL_FINISHED", step_id=spec.agent_id, agent_id=spec.agent_id,
                    status="failed", meta={"tool_id": tool_name, "call_id": call_id, "error_code": code},
                )
                retryable_error = isinstance(error, (RetryableToolError, TimeoutError))
                if attempt >= max_retries or not retryable_error:
                    break
                time.sleep(definition.backoff_seconds * (2 ** attempt))
        if isinstance(last_error, ToolUnavailable):
            raise ToolUnavailable(str(last_error)) from last_error
        raise ToolError(f"Tool {tool_name} failed: {type(last_error).__name__ if last_error else 'unknown'}") from last_error

    def _record_tool(
        self,
        spec: AgentSpec,
        call_id: str,
        tool_name: str,
        status: str,
        duration: float,
        error_code: str | None,
        arguments: dict[str, Any],
    ) -> None:
        self.events.tool_event({
            "ts": datetime.now(timezone.utc).isoformat(),
            "run_id": self.run_id,
            "trace_id": self.events.trace_id,
            "agent_id": spec.agent_id,
            "tool_id": tool_name,
            "call_id": call_id,
            "status": status,
            "duration_ms": round(duration * 1000),
            "error_code": error_code,
            "argument_keys": sorted(arguments.keys()),
        })

    def _write_artifact(self, arguments: dict[str, Any], _timeout: float) -> dict[str, Any]:
        name = str(arguments["name"])
        if Path(name).name != name or name in {"", ".", ".."}:
            raise ToolError("Artifact names must be a single safe path component.")
        path = self.run_dir / "artifacts" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        content = str(arguments["content"])
        with path.open("x", encoding="utf-8", newline="\n") as artifact_file:
            artifact_file.write(content)
        return {
            "type": str(arguments["artifact_type"]),
            "path": self._relative(path),
            "summary": f"{len(content.encode('utf-8'))} bytes",
        }

    def _read_changed_files(self, arguments: dict[str, Any], _timeout: float) -> dict[str, Any]:
        supported_suffixes = {".py", ".pyi", ".js", ".ts", ".html", ".css", ".md", ".json", ".yml", ".yaml"}
        files = []
        total_chars = 0
        for value in arguments["paths"]:
            relative = str(value).replace("\\", "/")
            unresolved = self.root / relative
            if unresolved.is_symlink():
                raise ToolError("Review path must resolve to a regular project file.")
            candidate = unresolved.resolve()
            if not candidate.is_relative_to(self.root):
                raise ToolError("Review path must resolve to a regular project file.")
            if candidate.suffix.lower() not in supported_suffixes:
                raise ToolError("Review tool only reads supported source and documentation files.")
            if any(part.lower() in {".git", "reports", "runs", "__pycache__"} for part in candidate.relative_to(self.root).parts):
                raise ToolError("Review tool refuses runtime data and Git metadata.")
            if not candidate.is_file() or candidate.stat().st_size > 10000:
                raise ToolError("Review file is missing or exceeds the size limit.")
            content = candidate.read_text(encoding="utf-8")
            total_chars += len(content)
            if total_chars > 20000:
                raise ToolError("Review context exceeds its bounded file-size limit.")
            files.append({"path": relative, "content": content})
        return {"files": files}

    def _build_archive(self, _arguments: dict[str, Any], timeout: float) -> dict[str, Any]:
        archive = self.run_dir / "artifacts" / "bookstore-deployable.zip"
        relative, digest = create_archive(self.root, archive, timeout)
        return {"path": relative, "sha256": digest}

    def _run_playwright(self, arguments: dict[str, Any], timeout: float) -> dict[str, Any]:
        test_path = (self.root / str(arguments["test_path"])).resolve()
        if not test_path.is_relative_to(self.run_dir / "artifacts"):
            raise ToolError("Playwright may run only test files generated in this run.")
        base_url = str(arguments["base_url"])
        completed = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", str(test_path)],
            cwd=self.root,
            env=self._subprocess_environment({"SDLC_BASE_URL": base_url}),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return {"returncode": completed.returncode}

    def _run_runtime_tests(self, arguments: dict[str, Any], timeout: float) -> dict[str, Any]:
        if arguments["test_path"] != "app/sdlc_ai/tests":
            raise ToolError("Runtime tests may run only the declared SDLC test suite.")
        completed = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "app/sdlc_ai/tests"],
            cwd=self.root,
            env=self._subprocess_environment(),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        summary_line = next(
            (line.strip() for line in reversed(completed.stdout.splitlines()) if " passed" in line or " failed" in line),
            "No pytest summary was produced.",
        )
        return {"returncode": completed.returncode, "summary": summary_line[:300]}

    @staticmethod
    def _subprocess_environment(extra: dict[str, str] | None = None) -> dict[str, str]:
        safe_names = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LOCALAPPDATA")
        environment = {name: os.environ[name] for name in safe_names if name in os.environ}
        environment["PYTHONIOENCODING"] = "utf-8"
        environment.update(extra or {})
        return environment

    def _deploy_local(self, arguments: dict[str, Any], timeout: float) -> dict[str, Any]:
        host = str(arguments["host"])
        port = int(arguments["port"])
        health_path = str(arguments["health_path"])
        if host != "127.0.0.1" or not 1 <= port <= 65535 or not health_path.startswith("/"):
            raise ToolError("Deployment target must be valid loopback configuration.")
        archive_path = (self.root / str(arguments["artifact_ref"])).resolve()
        if not archive_path.is_relative_to(self.run_dir / "artifacts") or not archive_path.is_file():
            raise ToolError("Deployment artifact must be a build archive in this run.")
        deployment_root = self.run_dir / "artifacts" / "local_deployment"
        deployment_root.mkdir(parents=True, exist_ok=False)
        with zipfile.ZipFile(archive_path) as archive:
            for entry in archive.infolist():
                target = (deployment_root / entry.filename).resolve()
                if not target.is_relative_to(deployment_root.resolve()):
                    raise ToolError("Build archive contains an unsafe path.")
                if entry.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(entry) as source, target.open("xb") as destination:
                    destination.write(source.read())
        app_dir = deployment_root / "app" / "Book_Store"
        if not (app_dir / "backend" / "main.py").is_file():
            raise ToolError("Build artifact does not contain the bookstore backend.")
        process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", host, "--port", str(port)],
            cwd=app_dir,
            env=self._subprocess_environment(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            shell=False,
        )
        url = f"http://{host}:{port}{health_path}"
        deadline = time.monotonic() + min(timeout, 20)
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise ToolError("Local service exited before its health check passed.")
            try:
                with urllib.request.urlopen(url, timeout=1) as response:
                    if 200 <= response.status < 300:
                        return {"deployment_ref": f"{url} (pid {process.pid})"}
            except (urllib.error.URLError, TimeoutError):
                time.sleep(0.25)
        process.terminate()
        raise ToolError("Local deployment health check timed out; the process was stopped.")

    def _git_commit(self, arguments: dict[str, Any], timeout: float) -> dict[str, Any]:
        paths = arguments.get("paths")
        message = str(arguments.get("message", "")).strip()
        if not isinstance(paths, list) or not paths or not message:
            raise ToolError("Commit requires explicit paths and a non-empty message.")
        safe_paths = []
        for item in paths:
            candidate = (self.root / str(item)).resolve()
            if not candidate.is_relative_to(self.root) or candidate == self.root:
                raise ToolError("Commit path is outside the project root.")
            safe_paths.append(candidate.relative_to(self.root).as_posix())
        staged = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=self.root, timeout=timeout)
        if staged.returncode != 0:
            raise ToolError("Refusing to commit because unrelated staged changes already exist.")
        subprocess.run(["git", "add", "--", *safe_paths], cwd=self.root, timeout=timeout, check=True)
        completed = subprocess.run(
            ["git", "commit", "-m", message],
            cwd=self.root,
            timeout=timeout,
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode:
            raise ToolError("Git commit failed; raw Git output was not logged.")
        return {"committed": True}

    def _git_push(self, arguments: dict[str, Any], timeout: float) -> dict[str, Any]:
        remote = str(arguments.get("remote", ""))
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", remote):
            raise ToolError("Push requires an explicit safe remote name.")
        branch_result = subprocess.run(
            ["git", "branch", "--show-current"], cwd=self.root, timeout=timeout,
            capture_output=True, text=True, check=True,
        )
        branch = branch_result.stdout.strip()
        if not branch:
            raise ToolError("Cannot push because the current branch is detached.")
        completed = subprocess.run(
            ["git", "push", "--", remote, branch],
            cwd=self.root,
            timeout=timeout,
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode:
            raise ToolError("Git push failed; raw Git output was not logged.")
        return {"pushed": True, "branch": branch}

    def _relative(self, path: Path) -> str:
        return path.resolve().relative_to(self.root).as_posix()
