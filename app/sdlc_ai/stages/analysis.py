from .common import StageContext, StageResult


def analyze(context: StageContext) -> StageResult:
    request = context.inputs["request"].strip()
    text = (
        "# Enhancement / Gap Analysis\n\n"
        "## Request\n\n"
        f"{request}\n\n"
        "## Current state\n\n"
        "Current state must be verified against the repository and supplied references; "
        "no unstated behavior is assumed.\n\n"
        "## Gap and target\n\n"
        "The requested change is the target state. The concrete gap and acceptance "
        "evidence must be confirmed during implementation and testing.\n\n"
        "## Assumptions\n\n"
        "- Only requirements supplied in this run are treated as facts.\n\n"
        "## Open questions\n\n"
        "- Resolve any missing product behavior before irreversible actions.\n"
    )
    artifact = context.artifact(f"step_{context.step_number:02d}_analysis.md", text)
    return StageResult({
        "analysis": text,
        "assumptions": ["Repository state and supplied sources must substantiate current-state claims."],
        "open_questions": ["Confirm any unspecified product behavior before irreversible actions."],
    }, [artifact])
