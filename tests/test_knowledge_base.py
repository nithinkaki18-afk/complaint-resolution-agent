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
