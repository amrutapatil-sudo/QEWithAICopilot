# Documentation Agent

```agent-spec-json
{
  "agent_id": "DOCS",
  "version": "1.0.0",
  "purpose": "Synchronize local project documentation and optionally publish to Confluence.",
  "responsibilities": ["Generate or update local documentation", "Report external publishing availability", "Publish only after approval"],
  "inputs_schema": {"type": "object", "required": ["run_summary"], "properties": {"run_summary": {"type": "string", "minLength": 1}}, "additionalProperties": false},
  "outputs_schema": {"type": "object", "required": ["readme_ref", "confluence_status"], "properties": {"readme_ref": {"type": "string"}, "confluence_status": {"type": "string", "enum": ["published", "not_found", "needs_approval", "failed"]}}, "additionalProperties": false},
  "allowed_tools": ["artifacts.write", "docs.publish_confluence"],
  "budgets": {"max_tool_calls": 4, "timeout_seconds": 180, "retries": 1, "backoff_seconds": 1, "max_iterations": 1, "token_budget": 4000, "context_budget_tokens": 8000},
  "approval_gates": ["confluence_publish"],
  "clean_handover_in": ["Run summary and generated artifact references"],
  "clean_handover_out": ["Local documentation artifact and explicit Confluence status"],
  "procedure": ["Write local documentation", "Detect configured publisher without reading credentials", "Report Not Found when no publisher adapter exists", "Pause before publishing"],
  "definition_of_done": ["Local docs are saved", "Confluence is published only with an adapter and approval, otherwise Not Found is explicit"]
}
```
