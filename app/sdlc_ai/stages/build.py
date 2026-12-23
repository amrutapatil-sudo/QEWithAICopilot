from .common import StageContext, StageResult


def build(context: StageContext) -> StageResult:
    test_output = context.previous("TEST")["outputs"]
    review_output = context.previous("REVIEW")["outputs"]
    blocking_findings = [
        finding for finding in review_output["findings"]
        if finding["severity"] in {"critical", "high"}
    ]
    if test_output["test_status"] != "passed" or blocking_findings:
        reasons = []
        if test_output["test_status"] != "passed":
            reasons.append("Required automated tests did not pass.")
        if blocking_findings:
            reasons.append(f"{len(blocking_findings)} blocking review finding(s) remain.")
        return StageResult(
            {"build_status": "failed", "artifact_ref": None},
            warnings=reasons,
            status="blocked",
        )
    result = context.invoke_tool("build.archive", {})
    artifact = {
        "type": "deployable_archive",
        "path": result["path"],
        "summary": f"ZIP archive, sha256={result['sha256']}",
    }
    return StageResult({"build_status": "built", "artifact_ref": result["path"]}, [artifact])
