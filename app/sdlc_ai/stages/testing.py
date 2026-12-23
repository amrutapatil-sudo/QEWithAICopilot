from __future__ import annotations

import json

from .common import StageContext, StageResult


def test(context: StageContext) -> StageResult:
    implementation = context.previous("IMPLEMENT")["outputs"]
    gherkin = (
        "Feature: Approved enhancement\n"
        "  Scenario: Requested behavior is implemented\n"
        "    Given the application is running with the approved change\n"
        "    When a user performs the requested workflow\n"
        "    Then the observable acceptance criteria are satisfied\n"
    )
    automation = '''"""Generated Playwright smoke test; set SDLC_BASE_URL before running."""
import os
import pytest
from playwright.sync_api import sync_playwright


def test_bookstore_page_is_reachable():
    base_url = os.environ.get("SDLC_BASE_URL")
    if not base_url:
        pytest.skip("Set SDLC_BASE_URL to the deployed local application.")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        response = page.goto(base_url, wait_until="domcontentloaded")
        assert response is not None and response.ok
        browser.close()
'''
    prefix = f"step_{context.step_number:02d}"
    gherkin_ref = context.artifact(f"{prefix}_acceptance.feature", gherkin, "gherkin")
    automation_ref = context.artifact(f"{prefix}_playwright_test.py", automation, "test_automation")
    runtime_result = context.invoke_tool("pytest.run", {"test_path": "app/sdlc_ai/tests"})
    runtime_test_status = "passed" if runtime_result["returncode"] == 0 else "failed"
    runtime_report = {
        "status": runtime_test_status,
        "summary": runtime_result["summary"],
    }
    runtime_report_ref = context.artifact(
        f"{prefix}_runtime_test_report.json",
        json.dumps(runtime_report, indent=2),
        "test_report",
    )
    if implementation["implementation_status"] != "implemented":
        ui_test_status = "not_run"
        ui_execution = {"status": ui_test_status, "reason": "Implementation is not available."}
    elif not context.config["testing"].get("base_url"):
        ui_test_status = "not_run"
        ui_execution = {"status": ui_test_status, "reason": "No test base_url is configured."}
    else:
        result = context.invoke_tool("playwright.run", {
            "test_path": automation_ref["path"],
            "base_url": context.config["testing"]["base_url"],
        })
        ui_test_status = "passed" if result["returncode"] == 0 else "failed"
        ui_execution = {"status": ui_test_status, "returncode": result["returncode"]}
    test_status = "passed" if runtime_test_status == "passed" and ui_test_status != "failed" else "failed"
    execution = {
        "runtime_tests": runtime_report,
        "playwright_ui": ui_execution,
        "status": test_status,
    }
    report_ref = context.artifact(
        f"{prefix}_test_report.json",
        json.dumps(execution, indent=2),
        "test_report",
    )
    warnings = []
    if ui_test_status == "not_run":
        warnings.append(ui_execution["reason"])
    if runtime_test_status == "failed":
        warnings.append("The SDLC runtime test suite failed.")
    return StageResult({
        "gherkin_ref": gherkin_ref["path"],
        "automation_ref": automation_ref["path"],
        "runtime_test_report_ref": runtime_report_ref["path"],
        "execution_report_ref": report_ref["path"],
        "runtime_test_status": runtime_test_status,
        "ui_test_status": ui_test_status,
        "test_status": test_status,
    }, [gherkin_ref, automation_ref, runtime_report_ref, report_ref], warnings=warnings)
