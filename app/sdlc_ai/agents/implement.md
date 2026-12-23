# Implementation Agent

```agent-spec-json
{
  "agent_id": "IMPLEMENT",
  "version": "1.0.0",
  "purpose": "Implement approved changes using Claude Code CLI through Codemie.",
  "responsibilities": ["Apply the approved implementation plan", "Record changed files and execution outcome", "Do not commit or push without separate approval"],
  "inputs_schema": {"type": "object", "required": ["design_ref", "plan_ref"], "properties": {"design_ref": {"type": "string", "minLength": 1}, "plan_ref": {"type": "string", "minLength": 1}}, "additionalProperties": false},
  "outputs_schema": {"type": "object", "required": ["implementation_status", "changed_files"], "properties": {"implementation_status": {"type": "string", "enum": ["implemented", "prepared", "unavailable"]}, "changed_files": {"type": "array", "items": {"type": "string"}}, "execution_ref": {"type": ["string", "null"]}}, "additionalProperties": false},
  "allowed_tools": ["artifacts.write", "codemie.claude_code", "git.commit", "git.push", "git.create_pull_request", "dependencies.change"],
  "budgets": {"max_tool_calls": 8, "timeout_seconds": 1200, "retries": 0, "backoff_seconds": 0, "max_iterations": 2, "token_budget": 10000, "context_budget_tokens": 16000},
  "approval_gates": ["code_changes", "git_commit", "git_push", "pull_request", "dependency_changes"],
  "clean_handover_in": ["Approved plan and design output references", "Explicit code_changes approval before invoking Codemie"],
  "clean_handover_out": ["Execution result and changed-file references", "Separate commit/push approval state when requested"],
  "procedure": ["Verify code_changes approval", "Invoke only the configured Codemie Claude Code adapter", "Pass only referenced plan/design artifacts and explicit task inputs", "Record tool result without secrets", "Do not commit, push, create a PR, or change dependencies without its own approval"],
  "definition_of_done": ["Execution result is explicit", "Changed files are recorded", "No code mutation or Git action occurs without the corresponding approval"]
}
```
