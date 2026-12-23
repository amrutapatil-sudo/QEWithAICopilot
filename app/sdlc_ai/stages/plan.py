from .common import StageContext, StageResult


def plan(context: StageContext) -> StageResult:
    analysis = context.previous("ANALYZE")["outputs"]["analysis"]
    steps = [
        "Confirm requirements and acceptance evidence from the analysis.",
        "Implement the approved enhancement in the existing application stack.",
        "Review changed code and execute focused automated tests.",
        "Build a deployable artifact and verify its contents.",
        "Pause for approval before local deployment, Git actions, or external publishing.",
    ]
    risks = [
        "Unspecified behavior may require product clarification.",
        "External providers may be unavailable; report Not Found or blocked rather than simulating success.",
    ]
    text = (
        "# Implementation Plan\n\n"
        "## Analysis basis\n\n"
        f"{analysis[:500]}\n\n"
        "## Sequence\n\n" + "\n".join(
        f"{index}. {step}" for index, step in enumerate(steps, 1)
        ) + "\n\n## Risks\n\n" + "\n".join(f"- {risk}" for risk in risks) + "\n"
    )
    artifact = context.artifact(f"step_{context.step_number:02d}_plan.md", text)
    return StageResult({"plan": steps, "risks": risks}, [artifact])
