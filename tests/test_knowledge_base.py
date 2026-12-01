"""
tests/test_knowledge_base.py — Knowledge base retrieval tests (Part A done-when).
Run: pytest tests/test_knowledge_base.py -v
"""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from src.knowledge_base import KnowledgeBase


@pytest.fixture
def kb():
    return KnowledgeBase()


# ---------------------------------------------------------------------------
# Original 5 tests (preserved)
# ---------------------------------------------------------------------------

def test_account_error_returns_reg_e(kb):
    """Part A done-when: 'How long does the bank have to investigate an account error?' → §1005.11(c)(1)"""
    results = kb.search("How long does the bank have to investigate an account error?")
    paragraph_ids = [r["paragraph_id"] for r in results]
    assert any("1005.11" in pid for pid in paragraph_ids), f"Expected Reg E, got {paragraph_ids}"


def test_credit_card_routes_to_reg_z(kb):
    rule = kb.retrieve("credit_card", "There is a charge on my statement I don't recognise")
    assert rule is not None
    assert "1026" in rule["paragraph_id"]
    assert rule["source"] == "Reg Z"


def test_bank_account_routes_to_reg_e(kb):
    rule = kb.retrieve("bank_account", "Transfer I didn't authorise taken from my checking account")
    assert rule is not None
    assert "1005" in rule["paragraph_id"]
    assert rule["source"] == "Reg E"


def test_money_transfer_routes_to_reg_e(kb):
    rule = kb.retrieve("money_transfer", "My mobile transfer never arrived at the recipient")
    assert rule is not None
    assert "1005" in rule["paragraph_id"]


def test_result_contains_source_url(kb):
    rule = kb.retrieve("credit_card", "disputed credit card charge")
    assert rule is not None
    assert rule["source_url"].startswith("https://")


# ---------------------------------------------------------------------------
# New tests for regulation cross-contamination and fee-only handling
# ---------------------------------------------------------------------------

def test_credit_card_does_not_return_reg_e(kb):
    """credit_card product must NOT return a 1005.x paragraph."""
    rule = kb.retrieve("credit_card", "There is a charge on my statement I don't recognise")
    assert rule is not None
    assert "1005" not in rule["paragraph_id"], (
        f"credit_card routing returned a Reg E paragraph: {rule['paragraph_id']}"
    )
    assert rule.get("regulation") == "1026", (
        f"Expected regulation=1026 for credit_card, got: {rule.get('regulation')}"
    )


def test_bank_account_does_not_return_reg_z(kb):
    """bank_account product must NOT return a 1026.x paragraph."""
    rule = kb.retrieve("bank_account", "Transfer I didn't authorise taken from my checking account")
    assert rule is not None
    assert "1026" not in rule["paragraph_id"], (
        f"bank_account routing returned a Reg Z paragraph: {rule['paragraph_id']}"
    )
    assert rule.get("regulation") == "1005", (
        f"Expected regulation=1005 for bank_account, got: {rule.get('regulation')}"
    )


def test_fee_only_complaint_returns_none(kb):
    """ATM fee narrative with no EFT/unauthorised keywords → retrieve() returns None."""
    rule = kb.retrieve(
        "bank_account",
        "My new savings account shows a $45 ATM fee I was told wouldn't apply to new customers."
    )
    assert rule is None, (
        f"Expected None for fee-only complaint, got: {rule}"
    )
