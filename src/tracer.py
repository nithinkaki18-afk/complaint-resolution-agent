"""
tracer.py — Step-level distributed tracing (mock of Application Insights).
In production: use opencensus-ext-azure or azure-monitor-opentelemetry.
"""

from __future__ import annotations
import datetime
from datetime import timezone as _tz
import json
from pathlib import Path

TRACE_PATH = Path(__file__).parent.parent / "trace_log.jsonl"


class Tracer:
    """Mock of Application Insights distributed tracing."""

    def __init__(self, path: Path = TRACE_PATH):
        self._path = path
        self._spans: dict[str, list[dict]] = {}

    def start_span(self, complaint_id: str, step: str) -> None:
        if complaint_id not in self._spans:
            self._spans[complaint_id] = []
        self._spans[complaint_id].append({
            "step": step,
            "start": datetime.datetime.now(_tz.utc).isoformat().replace("+00:00", "Z"),
            "end": None,
            "attributes": {},
        })

    def end_span(self, complaint_id: str, step: str, **attributes) -> None:
        spans = self._spans.get(complaint_id, [])
        for span in reversed(spans):
            if span["step"] == step and span["end"] is None:
                span["end"] = datetime.datetime.now(_tz.utc).isoformat().replace("+00:00", "Z")
                span["attributes"] = {k: str(v) for k, v in attributes.items()}
                self._flush_span(complaint_id, span)
                return

    def _flush_span(self, complaint_id: str, span: dict) -> None:
        with open(self._path, "a") as f:
            f.write(json.dumps({"complaint_id": complaint_id, **span}) + "\n")

    def print_trace(self, complaint_id: str) -> None:
        """Print a waterfall trace for a complaint (mirrors AI Foundry tracing UI)."""
        print(f"\n  🔍  Trace waterfall for {complaint_id}:")
        for span in self._spans.get(complaint_id, []):
            attrs = "  " + str(span["attributes"]) if span["attributes"] else ""
            print(f"      [{span['step']}] {span['start']} → {span['end']}{attrs}")
