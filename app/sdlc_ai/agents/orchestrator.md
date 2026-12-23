# SDLC Orchestrator / Router

The JSON block is the authoritative runtime contract for this agent.

```agent-spec-json
{
  "agent_id": "orchestrator",
  "version": "1.0.0",
  "purpose": "Route a run through the approved SDLC workflow and persist state transitions.",
  "responsibilities": ["Validate workflow configuration", "Route stage agents", "Enforce run budgets and approval pauses", "Persist and correlate run history"],
  "inputs_schema": {
    "type": "object",
    "required": ["request"],
    "properties": {"request": {"type": "string", "minLength": 1}},
    "additionalProperties": false
  },
  "outputs_schema": {
    "type": "object",
    "required": ["status", "completed_steps"],
    "properties": {
      "status": {"type": "string", "enum": ["ok", "needs_approval", "blocked", "failed"]},
      "completed_steps": {"type": "array", "items": {"type": "string"}},
      "pending_step": {"type": ["string", "null"]}
    },
    "additionalProperties": false
  },
  "allowed_tools": ["artifacts.write"],
  "budgets": {"max_tool_calls": 100, "timeout_seconds": 1800, "retries": 0, "backoff_seconds": 0, "max_iterations": 1, "token_budget": 30000, "context_budget_tokens": 50000},
  "approval_gates": ["code_changes", "git_commit", "git_push", "pull_request", "dependency_changes", "jira_create", "confluence_publish", "local_deploy"],
  "clean_handover_in": ["Run manifest and immutable config snapshot", "Validated initial request or prior step output references"],
  "clean_handover_out": ["Next stage ID and exact input envelope reference", "Run status and artifact references"],
  "procedure": ["Load and hash every Markdown agent specification", "Validate workflow graph and configured budgets", "Persist a typed input envelope before each stage", "Run independent REVIEW and TEST stages concurrently only after IMPLEMENT completes", "Pause before any pending approval gate", "Persist output envelope and transition event for every stage"],
  "definition_of_done": ["Every run has a unique run folder and correlated trace_id", "Each stage transition is recorded with monotonic seq", "No undeclared tool call or unapproved irreversible action is executed"]
}
```
