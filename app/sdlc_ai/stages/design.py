from .common import StageContext, StageResult


def design(context: StageContext) -> StageResult:
    plan = context.previous("PLAN")["outputs"]["plan"]
    prefix = f"step_{context.step_number:02d}"
    architecture = (
        "# Architecture\n\n"
        "The enhancement is implemented within the existing application boundaries. "
        "The SDLC runtime remains a separate Python package under `app/sdlc_ai`.\n\n"
        "```mermaid\n"
        "flowchart LR\n  Request --> Orchestrator --> Agents --> Artifacts\n"
        "  Agents --> ApprovalGate --> AllowlistedTools\n"
        "  Orchestrator --> EventLog\n"
        "```\n"
    )
    hld = (
        "# High-Level Design\n\n"
        "The orchestrator validates Markdown-defined agent contracts, persists typed "
        "handover envelopes, and routes the ordered workflow. Independent review and "
        "test stages may run concurrently after implementation is frozen.\n\n"
        "## Sequencing\n\n" + "\n".join(f"- {item}" for item in plan)
    )
    lld = (
        "# Low-Level Design\n\n"
        "- JSON Schema validation is applied at agent input/output boundaries.\n"
        "- Tool calls pass through the per-agent allowlist and call budget.\n"
        "- Run state is stored as immutable inputs/outputs plus append-only events.\n"
        "- Approval state is persisted separately and checked before irreversible tools.\n"
    )
    wireframes = (
        "# Wireframes\n\n"
        "UI changes are not implied by the supplied request. If a UI is in scope, attach "
        "a concrete screen design or mark the wireframe as not applicable."
    )
    artifacts = [
        context.artifact(f"{prefix}_architecture.md", architecture, "architecture"),
        context.artifact(f"{prefix}_hld.md", hld, "design"),
        context.artifact(f"{prefix}_lld.md", lld, "design"),
        context.artifact(f"{prefix}_wireframes.md", wireframes, "wireframe"),
    ]
    return StageResult({
        "architecture_ref": artifacts[0]["path"],
        "hld_ref": artifacts[1]["path"],
        "lld_ref": artifacts[2]["path"],
        "wireframes_ref": artifacts[3]["path"],
    }, artifacts)
