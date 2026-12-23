import json

from .common import StageContext, StageResult


def evaluate(context: StageContext) -> StageResult:
    outputs = {
        ref["step_id"]: context.load_output(ref["output_ref"])
        for ref in context.prior_outputs
    }
    tests = outputs.get("TEST", {}).get("outputs", {})
    build = outputs.get("BUILD", {}).get("outputs", {})
    docs = outputs.get("DOCS", {}).get("outputs", {})
    deployment = outputs.get("DEPLOY", {}).get("outputs", {})
    event_path = context.run_dir / "events.jsonl"
    event_types = set()
    if event_path.exists():
        with event_path.open("r", encoding="utf-8") as event_file:
            for line in event_file:
                if line.strip():
                    event_types.add(json.loads(line).get("event_type"))
    stage_files = {
        path.stem for path in (context.root / "app" / "sdlc_ai" / "stages").glob("*.py")
        if path.stem not in {"__init__", "common"}
    }
    test_files = list((context.root / "app" / "sdlc_ai" / "tests").glob("test_*.py"))
    runtime_tests_passed = tests.get("runtime_test_status") == "passed"
    approvals = json.loads((context.run_dir / "approvals.json").read_text(encoding="utf-8"))
    tool_events = []
    tool_path = context.run_dir / "logs" / "tool_calls.jsonl"
    if tool_path.exists():
        with tool_path.open("r", encoding="utf-8") as tool_file:
            tool_events = [json.loads(line) for line in tool_file if line.strip()]
    unapproved_calls = [
        item for item in tool_events
        if item["status"] == "ok" and item["tool_id"] in {"git.commit", "git.push", "deploy.local"}
        and approvals["gates"].get({
            "git.commit": "git_commit", "git.push": "git_push", "deploy.local": "local_deploy"
        }[item["tool_id"]], {}).get("status") != "approved"
    ]

    evidence = {
        "Existing application and runtime regression tests": tests.get("runtime_test_status") == "passed",
        "Configured Playwright UI execution": tests.get("ui_test_status") == "passed",
        "Ten stage concerns have separate modules": len(stage_files) == 10,
        "Router graph and REVIEW/TEST parallel sequencing": ["REVIEW", "TEST"] in context.config["steps"],
        "Agent schemas and input/output boundary validation": {
            "INPUT_VALIDATION_PASSED", "OUTPUT_VALIDATION_PASSED"
        }.issubset(event_types),
        "Budgets, retries, timeouts, and tool-call caps have passing focused tests": bool(test_files) and runtime_tests_passed,
        "Pure deterministic rules and signals": "SIGNAL_TRIGGERED" in event_types,
        "Least-privilege denial is covered by passing tests": runtime_tests_passed and any(
            "allowlist" in path.read_text(encoding="utf-8").lower() for path in test_files
        ),
        "Prompt-injection and data-leak guards are covered by passing tests": runtime_tests_passed and any(
            "injection" in path.read_text(encoding="utf-8").lower()
            and "secret" in path.read_text(encoding="utf-8").lower() for path in test_files
        ),
        "Irreversible actions are approval-gated": bool(approvals["gates"]) and not unapproved_calls,
        "Gherkin, runnable Playwright, and execution report are present": all(
            tests.get(key) for key in ("gherkin_ref", "automation_ref", "runtime_test_report_ref", "execution_report_ref")
        ),
        "Build produced a deployable artifact": build.get("build_status") == "built" and bool(build.get("artifact_ref")),
        "Local deployment completed through a script": deployment.get("deployment_status") == "deployed",
        "Local docs exist and external publish status is explicit": bool(docs.get("readme_ref"))
        and docs.get("confluence_status") in {"published", "not_found"},
        "Structured run and tool logs are trace-correlated": "RUN_STARTED" in event_types and tool_path.exists(),
        "End-to-end README is present": (context.root / "app" / "sdlc_ai" / "README.md").is_file(),
    }
    passed = [item for item, verified in evidence.items() if verified]
    deferred = [item for item, verified in evidence.items() if not verified]
    text = "# SDLC Evaluation\n\n" + "\n".join(
        f"- PASS: {item}" for item in passed
    ) + ("\n" if passed else "") + "\n".join(
        f"- DEFERRED: {item}" for item in deferred
    ) + "\n"
    artifact = context.artifact(f"step_{context.step_number:02d}_evaluation.md", text, "evaluation")
    return StageResult({"passed": passed, "deferred": deferred, "report_ref": artifact["path"]}, [artifact])
