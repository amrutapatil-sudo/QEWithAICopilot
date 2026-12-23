from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

from .event_store import EventStore
from .guardrails import GuardrailViolation
from .runtime import ApprovalStore, RuntimeErrorBase, WorkflowRuntime
from .specs import AgentSpec
from .tools import ApprovalRequired, ToolError, ToolRegistry


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the event-sourced Agentic SDLC workflow.")
    commands = parser.add_subparsers(dest="command", required=True)

    start = commands.add_parser("run", help="Create and execute a new workflow run.")
    start.add_argument("--request", required=True, help="Short enhancement request; never include secrets.")
    start.add_argument("--approve", action="append", default=[], metavar="GATE",
                       help="Explicitly approve a gate for this run; may be supplied multiple times.")

    resume = commands.add_parser("resume", help="Resume a paused workflow.")
    resume.add_argument("run_id")
    resume.add_argument("--approve", action="append", default=[], metavar="GATE")
    resume.add_argument("--deny", action="append", default=[], metavar="GATE")

    commit = commands.add_parser("git-commit", help="Commit only named paths after explicit approval.")
    commit.add_argument("--run-id", required=True)
    commit.add_argument("--paths", nargs="+", required=True)
    commit.add_argument("--message", required=True)
    commit.add_argument("--approve", action="store_true", help="Grant the git_commit approval gate.")

    push = commands.add_parser("git-push", help="Push the current branch after explicit approval.")
    push.add_argument("--run-id", required=True)
    push.add_argument("--remote", required=True)
    push.add_argument("--approve", action="store_true", help="Grant the git_push approval gate.")
    return parser


def _git_action(runtime: WorkflowRuntime, args: argparse.Namespace) -> dict[str, Any]:
    run_id = args.run_id
    if not re.fullmatch(r"[a-f0-9]{32}", run_id):
        raise RuntimeErrorBase("Invalid run ID.")
    run_dir = (runtime.run_root / run_id).resolve()
    if not run_dir.is_relative_to(runtime.run_root.resolve()) or not (run_dir / "manifest.json").is_file():
        raise RuntimeErrorBase("Run was not found.")
    manifest = runtime._read_json(run_dir / "manifest.json")
    events = EventStore(run_dir, run_id, manifest["trace_id"])
    approvals = ApprovalStore(run_dir / "approvals.json", runtime._all_gates(), events)
    spec: AgentSpec = runtime.specs["IMPLEMENT"]
    registry = ToolRegistry(
        runtime.root, run_dir, run_id, events, runtime.config,
        approvals.status, lambda gate, agent: approvals.request(gate, agent),
    )
    gate = "git_commit" if args.command == "git-commit" else "git_push"
    if args.approve:
        approvals.request(gate, "IMPLEMENT")
        approvals.decide(gate, "approved", "cli")
    if args.command == "git-commit":
        tool_name = "git.commit"
        tool_args = {"paths": args.paths, "message": args.message}
    else:
        tool_name = "git.push"
        tool_args = {"remote": args.remote}
    result = registry.invoke(
        spec, tool_name, tool_args,
        workflow_deadline=time.monotonic() + float(runtime.config["budgets"]["timeout_seconds"]),
    )
    return {"run_id": run_id, "tool": tool_name, "status": "ok", "result": result}


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        runtime = WorkflowRuntime()
        if args.command == "run":
            result = runtime.start(args.request, args.approve)
        elif args.command == "resume":
            result = runtime.resume(args.run_id, args.approve, args.deny)
        else:
            result = _git_action(runtime, args)
        print(json.dumps(result, indent=2))
        return 0 if result.get("status") in {"completed", "ok"} else 2
    except (RuntimeErrorBase, ApprovalRequired, GuardrailViolation, ToolError) as error:
        print(str(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
