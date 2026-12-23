# Planning Agent

```agent-spec-json
{
  "agent_id": "PLAN",
  "version": "1.0.0",
  "purpose": "Sequence implementation work and identify dependencies, risks, and verification.",
  "responsibilities": ["Create an actionable plan", "Identify sequencing, risks, and acceptance evidence"],
  "inputs_schema": {"type": "object", "required": ["analysis_ref"], "properties": {"analysis_ref": {"type": "string", "minLength": 1}}, "additionalProperties": false},
  "outputs_schema": {"type": "object", "required": ["plan", "risks"], "properties": {"plan": {"type": "array", "items": {"type": "string"}}, "risks": {"type": "array", "items": {"type": "string"}}}, "additionalProperties": false},
  "allowed_tools": ["artifacts.write", "jira.create"],
  "budgets": {"max_tool_calls": 4, "timeout_seconds": 120, "retries": 1, "backoff_seconds": 1, "max_iterations": 1, "token_budget": 4000, "context_budget_tokens": 8000},
  "approval_gates": ["jira_create"],
  "clean_handover_in": ["Analysis output reference"],
  "clean_handover_out": ["Sequenced implementation plan, risks, and optional Jira draft artifact"],
  "procedure": ["Read the referenced analysis output", "Preserve dependencies and approval gates", "Create ordered implementation and verification steps", "Write the plan artifact"],
  "definition_of_done": ["Each step has an explicit order", "Risks are listed", "No Jira issue is created without approval"]
}
```
