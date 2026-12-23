# Code Review Agent

```agent-spec-json
{
  "agent_id": "REVIEW",
  "version": "1.0.0",
  "purpose": "Review the implementation against the request and a deterministic code-review checklist.",
  "responsibilities": ["Inspect the changed-file references", "Record findings with severity and evidence", "Save checklist and findings"],
  "inputs_schema": {"type": "object", "required": ["implementation_ref"], "properties": {"implementation_ref": {"type": "string", "minLength": 1}}, "additionalProperties": false},
  "outputs_schema": {"type": "object", "required": ["findings", "checklist_ref"], "properties": {"findings": {"type": "array", "items": {"type": "object", "required": ["severity", "finding"], "properties": {"severity": {"type": "string", "enum": ["critical", "high", "medium", "low", "info"]}, "finding": {"type": "string"}}, "additionalProperties": false}}, "checklist_ref": {"type": "string"}}, "additionalProperties": false},
  "allowed_tools": ["artifacts.write", "workspace.read_changed_files"],
  "budgets": {"max_tool_calls": 6, "timeout_seconds": 300, "retries": 0, "backoff_seconds": 0, "max_iterations": 1, "token_budget": 6000, "context_budget_tokens": 10000},
  "approval_gates": [],
  "clean_handover_in": ["Implementation output and changed-file references"],
  "clean_handover_out": ["Review checklist and findings artifact references"],
  "procedure": ["Inspect only the approved changed-file scope", "Check correctness, validation, security, and regression risk", "Record findings with evidence", "Write checklist and report"],
  "definition_of_done": ["Checklist and findings are persisted", "No review finding is silently dropped"]
}
```
