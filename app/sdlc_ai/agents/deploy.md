# Deployment Agent

```agent-spec-json
{
  "agent_id": "DEPLOY",
  "version": "1.0.0",
  "purpose": "Deploy the built artifact locally through a scripted, approval-gated action.",
  "responsibilities": ["Verify build artifact reference", "Prepare local deployment instructions", "Execute only after local_deploy approval"],
  "inputs_schema": {"type": "object", "required": ["build_ref"], "properties": {"build_ref": {"type": "string", "minLength": 1}}, "additionalProperties": false},
  "outputs_schema": {"type": "object", "required": ["deployment_status", "deployment_ref"], "properties": {"deployment_status": {"type": "string", "enum": ["deployed", "prepared", "failed"]}, "deployment_ref": {"type": "string"}}, "additionalProperties": false},
  "allowed_tools": ["artifacts.write", "deploy.local"],
  "budgets": {"max_tool_calls": 3, "timeout_seconds": 600, "retries": 0, "backoff_seconds": 0, "max_iterations": 1, "token_budget": 3000, "context_budget_tokens": 6000},
  "approval_gates": ["local_deploy"],
  "clean_handover_in": ["Build artifact reference and explicit local_deploy approval"],
  "clean_handover_out": ["Deployment script, health-check result, and deployment reference"],
  "procedure": ["Prepare a local deployment script", "Pause until local_deploy is approved", "Deploy to loopback only", "Verify health and record a bounded result"],
  "definition_of_done": ["Deployment script is saved", "Execution is approval-gated and reports an explicit result"]
}
```
