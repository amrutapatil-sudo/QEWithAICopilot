from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .guardrails import sanitize_for_log


class EventStore:
    def __init__(self, run_dir: Path, run_id: str, trace_id: str) -> None:
        self.run_dir = run_dir
        self.run_id = run_id
        self.trace_id = trace_id
        self.path = run_dir / "events.jsonl"
        self.tool_path = run_dir / "logs" / "tool_calls.jsonl"
        self._lock = threading.Lock()
        self._seq = self._last_seq()

    def _last_seq(self) -> int:
        if not self.path.exists():
            return 0
        last = 0
        with self.path.open("r", encoding="utf-8") as event_file:
            for line in event_file:
                if line.strip():
                    last = int(json.loads(line)["seq"])
        return last

    def emit(
        self,
        event_type: str,
        *,
        step_id: str = "RUN",
        agent_id: str = "orchestrator",
        input_ref: str | None = None,
        output_ref: str | None = None,
        status: str,
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            self._seq += 1
            event: dict[str, Any] = {
                "ts": datetime.now(timezone.utc).isoformat(),
                "run_id": self.run_id,
                "trace_id": self.trace_id,
                "seq": self._seq,
                "event_type": event_type,
                "step_id": step_id,
                "agent_id": agent_id,
                "input_ref": input_ref,
                "output_ref": output_ref,
                "status": status,
                "meta": sanitize_for_log(meta or {}),
            }
            self._append(self.path, event)
            return event

    def tool_event(self, event: dict[str, Any]) -> None:
        with self._lock:
            safe_event = sanitize_for_log(event)
            self._append(self.tool_path, safe_event)

    @staticmethod
    def _append(path: Path, event: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="\n") as event_file:
            event_file.write(json.dumps(event, sort_keys=True, ensure_ascii=True) + "\n")
