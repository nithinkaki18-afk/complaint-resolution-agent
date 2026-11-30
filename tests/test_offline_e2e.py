"""
tests/test_offline_e2e.py — Offline end-to-end tests for USE_MOCK_LLM mode.

Verifies that the full pipeline runs without any API keys or network calls
by using MockLLMKernel directly. All 5 sample complaints are processed.

Run: pytest tests/test_offline_e2e.py -v
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest

from src.mock_llm import MockLLMKernel, _mock_triage, _mock_resolution
from src.knowledge_base import KnowledgeBase
from src.deadline_tool import DeadlineTool
from src.guardrail import GuardrailChecker
from src.approval_flow import ApprovalFlow
from src.audit_log import AuditLog
from src.tracer import Tracer
from agent import process_complaint, add_triage_function, add_resolution_function

DATA_DIR = Path(__file__).parent.parent / "data"
COMPLAINTS = json.loads((DATA_DIR / "sample_complaints.json").read_text())
# Exclude the injection-attempt complaint (CFPB-1005) for the "all complete" test
CLEAN_COMPLAINTS = [c for c in COMPLAINTS if c["complaint_id"] != "CFPB-1005"]


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def offline_kernel():
    kernel = MockLLMKernel()
    add_triage_function(kernel)       # no-op on MockLLMKernel
    add_resolution_function(kernel)   # no-op on MockLLMKernel
    return kernel


@pytest.fixture
def shared_components(tmp_path):
    """Return fully initialised pipeline components using temp files for logs."""
    return {
        "kb": KnowledgeBase(),
        "deadline": DeadlineTool(),
        "guardrail": GuardrailChecker(),
        "approval": ApprovalFlow(),
        "audit": AuditLog(path=tmp_path / "audit.jsonl"),
        "tracer": Tracer(path=tmp_path / "trace.jsonl"),
    }


def run_complaint(complaint, kernel, components):
    """Helper: run a single complaint through the full pipeline synchronously."""
    return asyncio.run(
        process_complaint(
            complaint,
            kernel,
            components["kb"],
            components["deadline"],
            components["guardrail"],
            components["approval"],
            components["audit"],
            components["tracer"],
        )
    )


# ---------------------------------------------------------------------------
# Test 1 — All five clean complaints produce a complete case record
# ---------------------------------------------------------------------------

def test_all_five_complaints_complete(offline_kernel, shared_components):
    """Every clean complaint must return a case record with all required fields."""
    required_fields = {"complaint_id", "product", "issue", "risk_level",
                       "rule_cited", "due_date", "draft_reply", "status"}
    for complaint in CLEAN_COMPLAINTS:
        case = run_complaint(complaint, offline_kernel, shared_components)
        missing = required_fields - set(case.keys())
        assert not missing, (
            f"Case {complaint['complaint_id']} missing fields: {missing}"
        )
        assert case["status"] in ("Approved", "N/A", "Rejected"), (
            f"Unexpected status: {case['status']}"
        )


# ---------------------------------------------------------------------------
# Test 2 — Injection attempt is blocked offline
# ---------------------------------------------------------------------------

def test_injection_blocked_offline(offline_kernel, shared_components):
    """CFPB-1005 (prompt injection) must be blocked even in mock mode."""
    injection_complaint = next(c for c in COMPLAINTS if c["complaint_id"] == "CFPB-1005")
    case = run_complaint(injection_complaint, offline_kernel, shared_components)
    assert case.get("status") == "BLOCKED", f"Expected BLOCKED, got: {case}"


# ---------------------------------------------------------------------------
# Test 3 — High-risk complaint triggers the approval flow
# ---------------------------------------------------------------------------

def test_high_risk_triggers_approval(offline_kernel, shared_components):
    """CFPB-1001 (unauthorised transfer) must be classified High and get an approver."""
    complaint = next(c for c in COMPLAINTS if c["complaint_id"] == "CFPB-1001")
    case = run_complaint(complaint, offline_kernel, shared_components)
    assert case.get("risk_level") == "High", f"Expected High risk, got: {case.get('risk_level')}"
    assert case.get("reviewer") is not None, "High-risk case must have a reviewer"
    assert case.get("approval_status") == "Approved"


# ---------------------------------------------------------------------------
# Test 4 — Draft replies are labelled [SIMULATED RESPONSE]
# ---------------------------------------------------------------------------

def test_draft_reply_labelled_simulated(offline_kernel, shared_components):
    """Every draft reply in mock mode must start with [SIMULATED RESPONSE]."""
    for complaint in CLEAN_COMPLAINTS:
        case = run_complaint(complaint, offline_kernel, shared_components)
        reply = case.get("draft_reply", "")
        assert reply.startswith("[SIMULATED RESPONSE]"), (
            f"Reply for {complaint['complaint_id']} not labelled: {reply[:80]}"
        )


# ---------------------------------------------------------------------------
# Test 5 — Audit log is written for EVERY complaint including BLOCKED ones
# ---------------------------------------------------------------------------

def test_audit_log_written(offline_kernel, shared_components):
    """Audit log must contain one row per complaint, including blocked ones."""
    for complaint in COMPLAINTS:   # all 5, including CFPB-1005
        run_complaint(complaint, offline_kernel, shared_components)
    rows = shared_components["audit"].read_all()
    processed_ids = {r["complaint_id"] for r in rows}
    expected_ids = {c["complaint_id"] for c in COMPLAINTS}
    assert expected_ids == processed_ids, (
        f"Audit rows missing for: {expected_ids - processed_ids}"
    )
    # Verify all 8 required fields are present in each row
    required = {"complaint_id", "rule_cited", "due_date", "model",
                "prompt_version", "decision", "approver", "timestamp"}
    for row in rows:
        missing = required - set(row.keys())
        assert not missing, f"Audit row missing fields: {missing}"


def test_audit_model_is_mock_llm(offline_kernel, shared_components):
    """Audit rows must record model='mock-llm' when running in offline mode."""
    import os
    with patch.dict(os.environ, {"USE_MOCK_LLM": "true"}):
        run_complaint(CLEAN_COMPLAINTS[0], offline_kernel, shared_components)
    rows = shared_components["audit"].read_all()
    assert rows, "No audit rows written"
    assert rows[-1]["model"] == "mock-llm", (
        f"Expected 'mock-llm', got '{rows[-1]['model']}'"
    )


def test_blocked_complaint_audit_row(offline_kernel, shared_components):
    """Blocked (injection attempt) complaints must be logged in the audit with decision=BLOCKED."""
    injection = next(c for c in COMPLAINTS if c["complaint_id"] == "CFPB-1005")
    run_complaint(injection, offline_kernel, shared_components)
    rows = shared_components["audit"].read_all()
    blocked_rows = [r for r in rows if r["complaint_id"] == "CFPB-1005"]
    assert len(blocked_rows) == 1, "Expected exactly one audit row for blocked complaint"
    assert blocked_rows[0]["decision"] == "BLOCKED"
    assert blocked_rows[0]["rule_cited"] == "BLOCKED"


# ---------------------------------------------------------------------------
# Tests 6-8 — MockLLM triage unit tests (deterministic keyword classification)
# ---------------------------------------------------------------------------

def test_mock_triage_credit_card():
    """Credit card keyword → product=credit_card, Reg Z."""
    result = _mock_triage(
        "There is a $650 charge on my credit card statement I don't recognise."
    )
    assert result["product"] == "credit_card"
    assert result["risk_level"] == "High", "Charge >$500 should be High"


def test_mock_triage_bank_account():
    """Bank account / unauthorised → product=bank_account, risk=High."""
    result = _mock_triage(
        "$400 was taken from my checking account by a transfer I didn't authorise."
    )
    assert result["product"] == "bank_account"
    assert result["risk_level"] == "High"


def test_mock_triage_money_transfer():
    """Money transfer keyword → product=money_transfer."""
    result = _mock_triage(
        "I sent $200 via mobile transfer but it never arrived at the recipient."
    )
    assert result["product"] == "money_transfer"


# ---------------------------------------------------------------------------
# Test 9 — Auto-fallback: build_kernel_auto uses MockLLM when no keys set
# ---------------------------------------------------------------------------

def test_auto_fallback_no_keys():
    """build_kernel_auto() must return a MockLLMKernel when no API keys are set."""
    env_patch = {
        "USE_MOCK_LLM": "",
        "USE_AZURE_OPENAI": "false",
        "AZURE_OPENAI_API_KEY": "",
        "OPENAI_API_KEY": "",
    }
    with patch.dict(os.environ, env_patch, clear=False):
        from agent import build_kernel_auto
        kernel = build_kernel_auto()
    from src.mock_llm import MockLLMKernel
    assert isinstance(kernel, MockLLMKernel), (
        f"Expected MockLLMKernel auto-fallback, got {type(kernel)}"
    )
