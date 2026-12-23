from .common import StageContext, StageResult


def deploy(context: StageContext) -> StageResult:
    build = context.previous("BUILD")["outputs"]
    approval = context.approval("local_deploy")
    script_source = context.root / "app" / "sdlc_ai" / "scripts" / "deploy_local.ps1"
    script = script_source.read_text(encoding="utf-8")
    artifact = context.artifact(f"step_{context.step_number:02d}_deploy_local.ps1", script, "deployment_script")
    if approval != "approved":
        return StageResult(
            {"deployment_status": "prepared", "deployment_ref": artifact["path"]},
            [artifact],
            warnings=["Local deployment is paused pending local_deploy approval."],
            status="needs_approval" if approval == "pending" else "blocked",
        )
    result = context.invoke_tool("deploy.local", {
        "artifact_ref": build["artifact_ref"],
        "host": context.config["deployment"]["host"],
        "port": context.config["deployment"]["port"],
        "health_path": context.config["deployment"]["health_path"],
    })
    return StageResult(
        {"deployment_status": "deployed", "deployment_ref": result["deployment_ref"]},
        [artifact],
    )
