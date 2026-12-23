import re

from .common import StageContext, StageResult


def review(context: StageContext) -> StageResult:
    implementation = context.previous("IMPLEMENT")["outputs"]
    checklist = [
        "Changes match the approved analysis and plan.",
        "Input and output boundaries are validated.",
        "Errors are surfaced and no success-shaped fallback hides failure.",
        "Sensitive data is not read, logged, or written.",
        "Approval gates and tool allowlists are respected.",
        "Existing application behavior is covered by regression tests.",
    ]
    findings = []
    warnings = []
    if implementation["implementation_status"] != "implemented" or not implementation["changed_files"]:
        findings.append({
            "severity": "info",
            "finding": "No changed files were available for code review; this review is deferred.",
        })
        warnings.append("Review is deferred until changed files are available.")
    else:
        if len(implementation["changed_files"]) > 5:
            findings.append({
                "severity": "info",
                "finding": "Review scope is limited to five files by the configured context budget.",
            })
            warnings.append("Additional changed files were not included in the deterministic review.")
        result = context.invoke_tool(
            "workspace.read_changed_files",
            {"paths": implementation["changed_files"][:5]},
        )
        checks = (
            (re.compile(r"\bshell\s*=\s*True\b", re.I), "high", "Subprocess execution enables a shell."),
            (re.compile(r"\beval\s*\("), "high", "Dynamic eval execution was found."),
            (re.compile(r"\bexec\s*\("), "high", "Dynamic exec execution was found."),
            (re.compile(r"\bpickle\.loads\s*\("), "high", "Unsafe pickle deserialization was found."),
            (re.compile(r"\bverify\s*=\s*False\b", re.I), "medium", "TLS verification is disabled."),
        )
        for file in result["files"]:
            for line_number, line in enumerate(file["content"].splitlines(), 1):
                for pattern, severity, description in checks:
                    if pattern.search(line):
                        findings.append({
                            "severity": severity,
                            "finding": f"{file['path']}:{line_number}: {description}",
                        })
        if not findings:
            findings.append({
                "severity": "info",
                "finding": "No configured deterministic review-pattern findings; this is not a full semantic review.",
            })
            warnings.append("Deterministic checks do not replace a full human or model-assisted review.")
    text = "# Code Review Checklist and Findings\n\n" + "\n".join(
        f"- [ ] {item}" for item in checklist
    ) + "\n\n## Findings\n\n" + (
        "\n".join(f"- **{item['severity']}**: {item['finding']}" for item in findings)
        if findings else "No findings recorded."
    )
    artifact = context.artifact(f"step_{context.step_number:02d}_review.md", text, "review")
    return StageResult({"findings": findings, "checklist_ref": artifact["path"]}, [artifact], warnings=warnings)
