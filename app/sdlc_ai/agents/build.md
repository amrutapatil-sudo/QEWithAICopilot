# Build Agent

```agent-spec-json
{
  "agent_id": "BUILD",
  "version": "1.0.0",
  "purpose": "Run the configured build checks and create a deployable artifact.",
  "responsibilities": ["Verify review and test evidence", "Build an artifact from the selected project revision", "Record build result"],
  "inputs_schema": {"type": "object", "required": ["implementation_ref", "test_ref"], "properties": {"implementation_ref": {"type": "string", "minLength": 1}, "test_ref": {"type": "string", "minLength": 1}}, "additionalProperties": false},
  "outputs_schema": {"type": "object", "required": ["build_status", "artifact_ref"], "properties": {"build_status": {"type": "string", "enum": ["built", "failed"]}, "artifact_ref": {"type": ["string", "null"]}}, "additionalProperties": false},
  "allowed_tools": ["artifacts.write", "build.archive"],
  "budgets": {"max_tool_calls": 4, "timeout_seconds": 600, "retries": 0, "backoff_seconds": 0, "max_iterations": 1, "token_budget": 4000, "context_budget_tokens": 8000},
  "approval_gates": [],
  "clean_handover_in": ["Implementation, review, and test output references"],
  "clean_handover_out": ["Build report and deployable artifact reference"],
  "procedure": ["Check required test and review evidence", "Create a deterministic archive excluding secrets and runtime data", "Record build outcome and artifact hash"],
  "definition_of_done": ["Build outcome is explicit", "Artifact is located under the run artifacts directory"]
}
```
