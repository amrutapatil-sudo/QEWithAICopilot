from .common import StageContext, StageResult


def document(context: StageContext) -> StageResult:
    summary = context.inputs["run_summary"]
    content = (
        "# SDLC Run Documentation\n\n"
        f"{summary}\n\n"
        "## Local publishing\n\n"
        "This document is saved with the run artifacts.\n\n"
        "## Confluence\n\n"
    )
    publisher_available = (
        context.config["integrations"].get("confluence") == "configured"
        and context.tool_available("docs.publish_confluence")
    )
    approval = context.approval("confluence_publish")
    if not publisher_available:
        confluence_status = "not_found"
        content += "Not Found: no Confluence publisher adapter is registered.\n"
    elif approval != "approved":
        confluence_status = "needs_approval" if approval == "pending" else "failed"
        content += "Publishing is paused pending approval.\n"
    else:
        result = context.invoke_tool("docs.publish_confluence", {"content": content})
        confluence_status = "published" if result.get("published") else "failed"
        content += f"Publish status: {confluence_status}.\n"
    artifact = context.artifact(f"step_{context.step_number:02d}_README.md", content, "documentation")
    status = "needs_approval" if confluence_status == "needs_approval" else (
        "blocked" if confluence_status == "failed" else "ok"
    )
    return StageResult(
        {"readme_ref": artifact["path"], "confluence_status": confluence_status},
        [artifact],
        status=status,
    )
