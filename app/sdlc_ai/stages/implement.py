import json

from .common import StageContext, StageResult


def implement(context: StageContext) -> StageResult:
    design = context.previous("DESIGN")["outputs"]
    plan = context.previous("PLAN")["outputs"]
    approval = context.approval("code_changes")
    if approval != "approved":
        return StageResult(
            {"implementation_status": "prepared", "changed_files": [], "execution_ref": None},
            warnings=["Claude Code via Codemie will not run until code_changes is approved."],
            status="needs_approval" if approval == "pending" else "blocked",
        )
    result = context.invoke_tool("codemie.claude_code", {
        "design_refs": [design["architecture_ref"], design["hld_ref"], design["lld_ref"]],
        "plan": plan["plan"],
        "request": context.previous("ANALYZE")["outputs"]["analysis"],
    })
    execution_ref = str(result["execution_ref"])
    changed = [str(path) for path in result.get("changed_files", [])]
    artifact = context.artifact(
        f"step_{context.step_number:02d}_implementation.json",
        json.dumps({"execution_ref": execution_ref, "changed_files": changed}, indent=2),
        "execution_report",
    )
    return StageResult({
        "implementation_status": "implemented",
        "changed_files": changed,
        "execution_ref": execution_ref,
    }, [artifact])
