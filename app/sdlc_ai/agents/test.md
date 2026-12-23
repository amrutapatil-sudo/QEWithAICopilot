# Testing Agent

```agent-spec-json
{
  "agent_id": "TEST",
  "version": "1.0.0",
  "purpose": "Create Gherkin acceptance scenarios, runnable Playwright automation, and an execution report.",
  "responsibilities": ["Derive tests from approved requirements", "Run configured test automation", "Persist results and failures"],
  "inputs_schema": {"type": "object", "required": ["implementation_ref", "test_framework"], "properties": {"implementation_ref": {"type": "string", "minLength": 1}, "test_framework": {"type": "string", "enum": ["playwright"]}}, "additionalProperties": false},
  "outputs_schema": {"type": "object", "required": ["gherkin_ref", "automation_ref", "runtime_test_report_ref", "execution_report_ref", "runtime_test_status", "ui_test_status", "test_status"], "properties": {"gherkin_ref": {"type": "string"}, "automation_ref": {"type": "string"}, "runtime_test_report_ref": {"type": "string"}, "execution_report_ref": {"type": "string"}, "runtime_test_status": {"type": "string", "enum": ["passed", "failed"]}, "ui_test_status": {"type": "string", "enum": ["passed", "failed", "not_run"]}, "test_status": {"type": "string", "enum": ["passed", "failed"]}}, "additionalProperties": false},
  "allowed_tools": ["artifacts.write", "pytest.run", "playwright.run"],
  "budgets": {"max_tool_calls": 8, "timeout_seconds": 900, "retries": 0, "backoff_seconds": 0, "max_iterations": 1, "token_budget": 6000, "context_budget_tokens": 10000},
  "approval_gates": [],
  "clean_handover_in": ["Implementation output, acceptance requirements, and configured test framework"],
  "clean_handover_out": ["Gherkin, runnable Playwright automation, and execution report"],
  "procedure": ["Create Gherkin scenarios from supplied requirements", "Create a Playwright script using explicit base URL configuration", "Run tests only when the target is available", "Persist the exact execution result including skipped or failed state"],
  "definition_of_done": ["Gherkin and runnable automation are saved", "Execution report states pass, fail, or not-run with reason"]
}
```
