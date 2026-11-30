"""
audit_log.py — Append-only audit log (mock of Azure Table Storage).
In production: replace with azure-data-tables SDK writes.
Schema mirrors the assignment Part E requirement (8 required fields).
"""

from __future__ import annotations
import json
import datetime
from datetime import timezone as _tz
from pathlib import Path

LOG_PATH = Path(__file__).parent.parent / "audit_log.jsonl"


class AuditLog:
    def __init__(self, path: Path = LOG_PATH):
        self._path = path

    def write(
        self,
        complaint_id: str,
        rule_cited: str,
        due_date: str | None,
        model: str,
        prompt_version: str,
        decision: str,
        approver: str,
    ) -> None:
        """Append one audit row (all 8 required fields from Part E)."""
        row = {
            "complaint_id": complaint_id,
            "rule_cited": rule_cited,
            "due_date": due_date,
            "model": model,
            "prompt_version": prompt_version,
            "decision": decision,
            "approver": approver,
            "timestamp": datetime.datetime.now(_tz.utc).isoformat().replace("+00:00", "Z"),
        }
        with open(self._path, "a") as f:
            f.write(json.dumps(row) + "\n")

    def read_all(self) -> list[dict]:
        if not self._path.exists():
            return []
        rows = []
        with open(self._path) as f:
            for line in f:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
        return rows
