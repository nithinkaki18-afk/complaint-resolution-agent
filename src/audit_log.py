"""
audit_log.py — Append-only audit log (mock of Azure Table Storage).
In production: replace with azure-data-tables SDK writes.
Schema mirrors the assignment Part E requirement (8 required fields).
Additional optional fields added for regulatory accuracy tracking.
"""

from __future__ import annotations
import json
import datetime
from datetime import timezone as _tz
from pathlib import Path
from typing import Optional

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
        # Optional extended fields
        citation: Optional[str] = None,
        deadline_type: Optional[str] = None,
        calculation_assumptions: Optional[str] = None,
        approval_required: Optional[bool] = None,
        execution_mode: Optional[str] = None,
    ) -> None:
        """Append one audit row (all 8 required fields from Part E, plus optional extended fields)."""
        row = {
            # --- 8 required fields (Part E) ---
            "complaint_id": complaint_id,
            "rule_cited": rule_cited,
            "due_date": due_date,
            "model": model,
            "prompt_version": prompt_version,
            "decision": decision,
            "approver": approver,
            "timestamp": datetime.datetime.now(_tz.utc).isoformat().replace("+00:00", "Z"),
        }
        # --- Optional extended fields (only written if provided) ---
        if citation is not None:
            row["citation"] = citation
        if deadline_type is not None:
            row["deadline_type"] = deadline_type
        if calculation_assumptions is not None:
            row["calculation_assumptions"] = calculation_assumptions
        if approval_required is not None:
            row["approval_required"] = approval_required
        if execution_mode is not None:
            row["execution_mode"] = execution_mode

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
