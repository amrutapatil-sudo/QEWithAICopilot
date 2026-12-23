# Design Agent

```agent-spec-json
{
  "agent_id": "DESIGN",
  "version": "1.0.0",
  "purpose": "Produce architecture, HLD, LLD, and wireframe-level design artifacts.",
  "responsibilities": ["Describe components and boundaries", "Specify data flow and interfaces", "Produce text wireframes where relevant"],
  "inputs_schema": {"type": "object", "required": ["analysis_ref", "plan_ref"], "properties": {"analysis_ref": {"type": "string", "minLength": 1}, "plan_ref": {"type": "string", "minLength": 1}}, "additionalProperties": false},
  "outputs_schema": {"type": "object", "required": ["architecture_ref", "hld_ref", "lld_ref", "wireframes_ref"], "properties": {"architecture_ref": {"type": "string"}, "hld_ref": {"type": "string"}, "lld_ref": {"type": "string"}, "wireframes_ref": {"type": "string"}}, "additionalProperties": false},
  "allowed_tools": ["artifacts.write"],
  "budgets": {"max_tool_calls": 8, "timeout_seconds": 180, "retries": 1, "backoff_seconds": 1, "max_iterations": 1, "token_budget": 6000, "context_budget_tokens": 10000},
  "approval_gates": [],
  "clean_handover_in": ["Analysis and plan output references"],
  "clean_handover_out": ["Architecture, HLD, LLD, and wireframe artifact references"],
  "procedure": ["Read only referenced analysis and plan artifacts", "Define components and interfaces", "Document high- and low-level design", "Provide a text wireframe or mark it not applicable", "Write each design artifact"],
  "definition_of_done": ["Four design deliverables are referenced", "Design follows the plan and records assumptions"]
}
```
