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
                       "rule_cited", "draft_reply", "status"}
    # due_date is intentionally None for MANUAL_REVIEW_REQUIRED cases (CFPB-1004)
    for complaint in CLEAN_COMPLAINTS:
        case = run_complaint(complaint, offline_kernel, shared_components)
        missing = required_fields - set(case.keys())
        assert not missing, (
            f"Case {complaint['complaint_id']} missing fields: {missing}"
        )
        # Status must be one of the valid values including MANUAL_REVIEW_REQUIRED
        valid_statuses = {"Approved", "PROCESSED", "Rejected", "MANUAL_REVIEW_REQUIRED"}
        assert case["status"] in valid_statuses, (
            f"Unexpected status '{case['status']}' for {complaint['complaint_id']}"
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


# ---------------------------------------------------------------------------
# New Tests — status labels, reviewer format, manual review, Reg Z dates
# ---------------------------------------------------------------------------

def test_normal_risk_status_is_processed(offline_kernel, shared_components):
    """CFPB-1003 (money transfer, normal risk, eligible) → status must be PROCESSED."""
    complaint = next(c for c in COMPLAINTS if c["complaint_id"] == "CFPB-1003")
    case = run_complaint(complaint, offline_kernel, shared_components)
    assert case.get("risk_level") == "Normal", (
        f"Expected Normal risk for CFPB-1003, got: {case.get('risk_level')}"
    )
    assert case.get("status") == "PROCESSED", (
        f"Expected PROCESSED status for eligible normal-risk case CFPB-1003, got: {case.get('status')}"
    )


def test_fee_complaint_status_is_manual_review(offline_kernel, shared_components):
    """CFPB-1004 is a fee-only complaint with no Reg E element → status must be MANUAL_REVIEW_REQUIRED."""
    complaint = next(c for c in COMPLAINTS if c["complaint_id"] == "CFPB-1004")
    case = run_complaint(complaint, offline_kernel, shared_components)
    assert case.get("risk_level") == "Normal", (
        f"Expected Normal risk for CFPB-1004, got: {case.get('risk_level')}"
    )
    assert case.get("status") == "MANUAL_REVIEW_REQUIRED", (
        f"Expected MANUAL_REVIEW_REQUIRED for fee-only case CFPB-1004, got: {case.get('status')}"
    )
    assert case.get("due_date") is None, (
        f"Expected due_date=None for MANUAL_REVIEW_REQUIRED case, got: {case.get('due_date')}"
    )
    assert case.get("needs_manual_review") is True


def test_high_risk_approval_labelled_simulated(offline_kernel, shared_components):
    """CFPB-1001 high-risk → reviewer must start with 'SIMULATED-'."""
    complaint = next(c for c in COMPLAINTS if c["complaint_id"] == "CFPB-1001")
    case = run_complaint(complaint, offline_kernel, shared_components)
    reviewer = case.get("reviewer")
    assert reviewer is not None, "High-risk case must have a reviewer"
    assert reviewer.startswith("SIMULATED-"), (
        f"Reviewer must start with SIMULATED-, got: {reviewer}"
    )


def test_missing_eligibility_flags_manual_review(offline_kernel, shared_components):
    """Complaint with is_new_account=True and no first_deposit_date → needs_manual_review=True."""
    complaint = {
        "complaint_id": "CFPB-TEST-NFA",
        "narrative": "$200 was taken from my checking account by a transfer I didn't authorise.",
        "product": "Checking or savings account",
        "issue": "Problem with a transaction",
        "synthetic_error_reported_date": "2025-03-10",
        "synthetic_transaction_type": "EFT",
        "synthetic_is_new_account": True,
        "synthetic_first_deposit_date": None,  # missing!
        "synthetic_billing_cycle_days": None,
    }
    case = run_complaint(complaint, offline_kernel, shared_components)
    assert case.get("needs_manual_review") is True, (
        f"Expected needs_manual_review=True when first_deposit_date missing, got: {case}"
    )


def test_reg_z_has_separate_ack_and_resolution_dates(offline_kernel, shared_components):
    """CFPB-1002 (credit card) → case must have both ack_due_date and resolution_due_date."""
    complaint = next(c for c in COMPLAINTS if c["complaint_id"] == "CFPB-1002")
    case = run_complaint(complaint, offline_kernel, shared_components)
    assert case.get("ack_due_date") is not None, (
        f"CFPB-1002 must have ack_due_date, got: {case.get('ack_due_date')}"
    )
    assert case.get("resolution_due_date") is not None, (
        f"CFPB-1002 must have resolution_due_date, got: {case.get('resolution_due_date')}"
    )
    # They must be different
    assert case["ack_due_date"] != case["resolution_due_date"], (
        "ack_due_date and resolution_due_date must be different for Reg Z"
    )


# ---------------------------------------------------------------------------
# Citation consistency tests (new)
# ---------------------------------------------------------------------------

def test_cfpb1003_citation_consistency(offline_kernel, shared_components):
    """
    CFPB-1003 (money transfer, new account, ACH) must use §1005.11(c)(3)(i) consistently:
    - deadline tool citation matches KB paragraph_id
    - case record rule_cited matches deadline citation
    - audit log records consistent citation
    """
    complaint = next(c for c in COMPLAINTS if c["complaint_id"] == "CFPB-1003")
    case = run_complaint(complaint, offline_kernel, shared_components)

    # Deadline tool must apply the new-account 20-bd rule
    assert case.get("citation") == "12 CFR §1005.11(c)(3)(i)", (
        f"CFPB-1003 citation must be §1005.11(c)(3)(i), got: {case.get('citation')}"
    )
    # KB paragraph_id must match the deadline citation's bare paragraph
    assert case.get("rule_cited") == "1005.11(c)(3)(i)", (
        f"CFPB-1003 rule_cited must be 1005.11(c)(3)(i), got: {case.get('rule_cited')}"
    )
    # Draft reply must reference the correct citation, not the 90-day extension
    reply = case.get("draft_reply", "")
    assert "90" not in reply or "outer limit" in reply.lower() or "1005.11(c)(3)(i)" in reply, (
        f"CFPB-1003 reply must not mention 90-day extension: {reply[:200]}"
    )
    # Audit log must record consistent citation
    rows = shared_components["audit"].read_all()
    cfpb1003_rows = [r for r in rows if r["complaint_id"] == "CFPB-1003"]
    assert cfpb1003_rows, "No audit row for CFPB-1003"
    assert cfpb1003_rows[-1].get("citation") == "12 CFR §1005.11(c)(3)(i)", (
        f"Audit citation mismatch: {cfpb1003_rows[-1].get('citation')}"
    )


def test_cfpb1002_billing_cycle_flags_manual_review(offline_kernel, shared_components):
    """
    CFPB-1002 Reg Z — billing_cycle_days=30 → resolution is an approximation.
    - outer_limit_due_date must be present
    - needs_manual_review must be True (cycle boundaries unknown)
    - ack and resolution dates must be separate
    - status must be Approved (rule exists, risk is High)
    """
    complaint = next(c for c in COMPLAINTS if c["complaint_id"] == "CFPB-1002")
    case = run_complaint(complaint, offline_kernel, shared_components)

    assert case.get("ack_due_date") == "2025-04-04", (
        f"Ack due date mismatch: {case.get('ack_due_date')}"
    )
    assert case.get("resolution_due_date") == "2025-05-04", (
        f"Resolution due date mismatch: {case.get('resolution_due_date')}"
    )
    assert case.get("outer_limit_due_date") == "2025-06-03", (
        f"Outer limit date mismatch: {case.get('outer_limit_due_date')}"
    )
    # Billing cycle boundary approximation must be flagged
    assert case.get("needs_manual_review") is True, (
        "CFPB-1002 must flag needs_manual_review=True (billing cycle boundary approximation)"
    )
    # Case still goes through approval (rule exists, High risk)
    assert case.get("status") == "Approved", (
        f"CFPB-1002 must be Approved despite manual_review flag (rule exists): {case.get('status')}"
    )


def test_manual_review_propagates_to_audit(offline_kernel, shared_components):
    """
    CFPB-1004 manual review reason must be recorded in the audit log.
    """
    complaint = next(c for c in COMPLAINTS if c["complaint_id"] == "CFPB-1004")
    run_complaint(complaint, offline_kernel, shared_components)
    rows = shared_components["audit"].read_all()
    cfpb1004_rows = [r for r in rows if r["complaint_id"] == "CFPB-1004"]
    assert cfpb1004_rows, "No audit row for CFPB-1004"
    row = cfpb1004_rows[-1]
    assert row["decision"] == "MANUAL_REVIEW_REQUIRED", (
        f"CFPB-1004 audit decision must be MANUAL_REVIEW_REQUIRED, got: {row['decision']}"
    )
    assert row.get("due_date") is None, (
        f"CFPB-1004 audit due_date must be None, got: {row.get('due_date')}"
    )


# ---------------------------------------------------------------------------
# Provider selection regression tests (no credentials required)
# ---------------------------------------------------------------------------

def test_build_kernel_azure_openai_init():
    """
    build_kernel() with USE_AZURE_OPENAI=true must return a real sk.Kernel
    (not MockLLMKernel). The kernel is constructed from env vars — no actual
    network call is made during construction.
    """
    import os
    env_patch = {
        "USE_MOCK_LLM": "false",
        "USE_AZURE_OPENAI": "true",
        "AZURE_OPENAI_ENDPOINT": "https://test.openai.azure.com/",
        "AZURE_OPENAI_DEPLOYMENT": "gpt-4o",
        "AZURE_OPENAI_API_KEY": "test-key-placeholder",
        "OPENAI_API_KEY": "",
    }
    with patch.dict(os.environ, env_patch, clear=False):
        from agent import build_kernel
        import semantic_kernel as sk
        kernel = build_kernel()
    assert isinstance(kernel, sk.Kernel), (
        f"Azure OpenAI path must return sk.Kernel, got {type(kernel)}"
    )
    # Must NOT be a MockLLMKernel
    from src.mock_llm import MockLLMKernel
    assert not isinstance(kernel, MockLLMKernel), (
        "Azure OpenAI path must not return MockLLMKernel"
    )


def test_build_kernel_openai_init():
    """
    build_kernel() with USE_AZURE_OPENAI=false and OPENAI_API_KEY set must return sk.Kernel.
    No actual network call is made during construction.
    """
    import os
    env_patch = {
        "USE_MOCK_LLM": "false",
        "USE_AZURE_OPENAI": "false",
        "AZURE_OPENAI_API_KEY": "",
        "OPENAI_API_KEY": "sk-test-placeholder",
        "OPENAI_MODEL": "gpt-4o-mini",
    }
    with patch.dict(os.environ, env_patch, clear=False):
        from agent import build_kernel
        import semantic_kernel as sk
        kernel = build_kernel()
    assert isinstance(kernel, sk.Kernel), (
        f"OpenAI path must return sk.Kernel, got {type(kernel)}"
    )
    from src.mock_llm import MockLLMKernel
    assert not isinstance(kernel, MockLLMKernel), (
        "OpenAI path must not return MockLLMKernel"
    )


def test_build_kernel_auto_selects_azure_when_key_set():
    """
    build_kernel_auto() with USE_AZURE_OPENAI=true and a key must return sk.Kernel.
    """
    import os
    env_patch = {
        "USE_MOCK_LLM": "false",
        "USE_AZURE_OPENAI": "true",
        "AZURE_OPENAI_ENDPOINT": "https://test.openai.azure.com/",
        "AZURE_OPENAI_DEPLOYMENT": "gpt-4o",
        "AZURE_OPENAI_API_KEY": "test-key-placeholder",
        "OPENAI_API_KEY": "",
    }
    with patch.dict(os.environ, env_patch, clear=False):
        from agent import build_kernel_auto
        import semantic_kernel as sk
        kernel = build_kernel_auto()
    assert isinstance(kernel, sk.Kernel), (
        f"build_kernel_auto with Azure key must return sk.Kernel, got {type(kernel)}"
    )


def test_build_kernel_auto_selects_openai_when_key_set():
    """
    build_kernel_auto() with OPENAI_API_KEY and no Azure must return sk.Kernel.
    """
    import os
    env_patch = {
        "USE_MOCK_LLM": "false",
        "USE_AZURE_OPENAI": "false",
        "AZURE_OPENAI_API_KEY": "",
        "OPENAI_API_KEY": "sk-test-placeholder",
    }
    with patch.dict(os.environ, env_patch, clear=False):
        from agent import build_kernel_auto
        import semantic_kernel as sk
        kernel = build_kernel_auto()
    assert isinstance(kernel, sk.Kernel), (
        f"build_kernel_auto with OpenAI key must return sk.Kernel, got {type(kernel)}"
    )
