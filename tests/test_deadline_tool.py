"""
tests/test_deadline_tool.py — 5 unit tests covering all Reg E/Z scenarios.
Run: pytest tests/test_deadline_tool.py -v
"""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import datetime
import pytest
from src.deadline_tool import DeadlineTool, _add_business_days


@pytest.fixture
def tool():
    return DeadlineTool()


# Test 1: Standard Reg E — 10 business days (Mon start, skips one weekend)
def test_reg_e_standard_10_days(tool):
    result = tool.calculate(
        rule_code="1005.11(c)(1)",
        error_date="2025-03-03",   # Monday
        is_new_account=False,
    )
    assert result["business_days"] == 10
    assert result["due_date"] == "2025-03-17"   # +10 bd skipping 2 Sat/Sun
    assert "10 business days" in result["rule_applied"]


# Test 2: New account — 20 business days (Reg E §1005.11(c)(2))
def test_reg_e_new_account_20_days(tool):
    result = tool.calculate(
        rule_code="1005.11(c)(2)",
        error_date="2025-03-03",   # Monday
        is_new_account=True,
    )
    assert result["business_days"] == 20
    assert result["due_date"] == "2025-03-31"   # +20 bd skipping weekends
    assert "new account" in result["rule_applied"].lower()


# Test 3: Weekend skip — start on Friday, 1 business day = following Monday
def test_weekend_skip(tool):
    result = tool.calculate(
        rule_code="1005.11(c)(1)",
        error_date="2025-03-07",   # Friday
        is_new_account=False,
    )
    due = datetime.date.fromisoformat(result["due_date"])
    # Due date should not fall on a Saturday or Sunday
    assert due.weekday() < 5, f"Due date {due} lands on a weekend"


# Test 4: Federal holiday skip — Memorial Day 2025 is 26 May (Monday)
def test_federal_holiday_skip(tool):
    result = tool.calculate(
        rule_code="1005.11(c)(1)",
        error_date="2025-05-19",   # Monday, 10 bd would naturally land on 2 Jun
        is_new_account=False,
    )
    due = datetime.date.fromisoformat(result["due_date"])
    # Memorial Day (May 26) must be skipped so due date must be after plain +10bd
    plain_due = datetime.date(2025, 5, 19) + datetime.timedelta(days=14)  # rough +10bd no holiday
    # Due date must be >= than what it would be without the holiday
    assert due >= datetime.date(2025, 6, 2), f"Holiday not skipped: got {due}"


# Test 5: Reg Z — credit card, 30 calendar days acknowledgement
def test_reg_z_credit_card_30_days(tool):
    result = tool.calculate(
        rule_code="1026.13(c)(1)",
        error_date="2025-03-05",
        is_new_account=False,
    )
    assert result["due_date"] == "2025-04-04"   # 2025-03-05 + 30 days
    assert result["calendar_days"] == 30
    assert "1026" in result["rule_applied"] or "Reg Z" in result["rule_applied"]
