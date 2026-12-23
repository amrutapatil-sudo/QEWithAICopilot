# Evaluation Agent

```agent-spec-json
{
  "agent_id": "EVALUATE",
  "version": "1.0.0",
  "purpose": "Evaluate run evidence against the capstone definition of done and report pass/deferred status.",
  "responsibilities": ["Check prior step outputs and required artifacts", "Report explicit pass/fail/deferred items"],
  "inputs_schema": {"type": "object", "required": ["run_summary"], "properties": {"run_summary": {"type": "string", "minLength": 1}}, "additionalProperties": false},
  "outputs_schema": {"type": "object", "required": ["passed", "deferred", "report_ref"], "properties": {"passed": {"type": "array", "items": {"type": "string"}}, "deferred": {"type": "array", "items": {"type": "string"}}, "report_ref": {"type": "string"}}, "additionalProperties": false},
  "allowed_tools": ["artifacts.write"],
  "budgets": {"max_tool_calls": 3, "timeout_seconds": 180, "retries": 0, "backoff_seconds": 0, "max_iterations": 1, "token_budget": 4000, "context_budget_tokens": 8000},
  "approval_gates": [],
  "clean_handover_in": ["Run status, event references, and output/artifact references"],
  "clean_handover_out": ["Evaluation report with individually listed passing and deferred criteria"],
  "procedure": ["Evaluate only persisted run evidence", "Mark absent integrations or approvals as deferred", "List every required criterion explicitly", "Write evaluation report"],
  "definition_of_done": ["Every evaluation item is explicitly pass, fail, or deferred", "Report references evidence"]
}
```
