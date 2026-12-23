from __future__ import annotations

from typing import Any


STEP_IDS = {
    "ANALYZE",
    "PLAN",
    "DESIGN",
    "IMPLEMENT",
    "REVIEW",
    "TEST",
    "BUILD",
    "DEPLOY",
    "DOCS",
    "EVALUATE",
}

ENVELOPE_INPUT_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": [
        "trace_id",
        "run_id",
        "step_id",
        "state_version",
        "project_root",
        "config_snapshot_ref",
        "prior_outputs",
        "prior_artifacts",
        "inputs",
        "decisions",
        "constraints",
    ],
    "properties": {
        "trace_id": {"type": "string", "minLength": 1},
        "run_id": {"type": "string", "minLength": 1},
        "step_id": {"type": "string", "enum": sorted(STEP_IDS)},
        "state_version": {"type": "integer", "minimum": 1},
        "project_root": {"type": "string", "minLength": 1},
        "config_snapshot_ref": {"type": "string", "minLength": 1},
        "prior_outputs": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["step_id", "output_ref"],
                "properties": {
                    "step_id": {"type": "string", "enum": sorted(STEP_IDS)},
                    "output_ref": {"type": "string", "minLength": 1},
                },
                "additionalProperties": False,
            },
        },
        "prior_artifacts": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["type", "path"],
                "properties": {
                    "type": {"type": "string", "minLength": 1},
                    "path": {"type": "string", "minLength": 1},
                },
                "additionalProperties": False,
            },
        },
        "inputs": {"type": "object"},
        "decisions": {"type": "object"},
        "constraints": {"type": "object"},
    },
    "additionalProperties": False,
}

ENVELOPE_OUTPUT_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": [
        "trace_id",
        "run_id",
        "step_id",
        "state_version",
        "status",
        "summary",
        "outputs",
        "artifacts",
        "needs_approval",
        "warnings",
    ],
    "properties": {
        "trace_id": {"type": "string", "minLength": 1},
        "run_id": {"type": "string", "minLength": 1},
        "step_id": {"type": "string", "enum": sorted(STEP_IDS)},
        "state_version": {"type": "integer", "minimum": 1},
        "status": {
            "type": "string",
            "enum": ["ok", "needs_approval", "blocked", "failed"],
        },
        "summary": {"type": "string"},
        "outputs": {"type": "object"},
        "artifacts": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["type", "path", "summary"],
                "properties": {
                    "type": {"type": "string", "minLength": 1},
                    "path": {"type": "string", "minLength": 1},
                    "summary": {"type": "string"},
                },
                "additionalProperties": False,
            },
        },
        "needs_approval": {"type": "array", "items": {"type": "string"}},
        "warnings": {"type": "array", "items": {"type": "string"}},
    },
    "additionalProperties": False,
}
