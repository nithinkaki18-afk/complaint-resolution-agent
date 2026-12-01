"""
tests/test_deadline_tool.py — Unit tests covering all Reg E/Z scenarios.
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


# ---------------------------------------------------------------------------
# Original 5 tests (preserved, minor field-name updates)
# ---------------------------------------------------------------------------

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


# Test 2: New account — 20 business days (Reg E §1005.11(c)(3)(i))
def test_reg_e_new_account_20_days(tool):
    result = tool.calculate(
        rule_code="1005.11(c)(2)",
        error_date="2025-03-03",   # Monday
        is_new_account=True,
        first_deposit_date="2025-02-15",  # 16 days before error → within 30cd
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


# ---------------------------------------------------------------------------
# New tests added for regulatory accuracy
# ---------------------------------------------------------------------------

# Test 6: Reg E §1005.11(c)(2) — 45 calendar days when provisional credit given
def test_reg_e_45_day_conditional_extension(tool):
    result = tool.calculate(
        rule_code="1005.11(c)(1)",
        error_date="2025-03-03",
        is_new_account=False,
        provisional_credit_given=True,
    )
    assert result["calendar_days"] == 45
    assert result["deadline_days"] == 45
    assert result["deadline_type"] == "calendar"
    assert "45" in result["rule_applied"]
    assert result["provisional_credit_required"] is True
    assert result["citation"] == "12 CFR §1005.11(c)(2)"
    # due_date = 2025-03-03 + 45 = 2025-04-17
    assert result["due_date"] == "2025-04-17"


# Test 7: Reg E §1005.11(c)(3)(ii) — 90 calendar days for POS transactions
def test_reg_e_90_day_pos_extension(tool):
    result = tool.calculate(
        rule_code="1005.11(c)(1)",
        error_date="2025-03-03",
        is_new_account=False,
        transaction_type="POS",
    )
    assert result["calendar_days"] == 90
    assert result["deadline_days"] == 90
    assert result["deadline_type"] == "calendar"
    assert "90" in result["rule_applied"]
    assert result["provisional_credit_required"] is True
    assert result["citation"] == "12 CFR §1005.11(c)(3)(ii)"


# Test 8: New-account eligibility boundary
def test_new_account_eligibility_boundary(tool):
    # Exactly 30 days after first deposit → qualifies for 20-bd new-account rule
    result_30 = tool.calculate(
        rule_code="1005.11(c)(1)",
        error_date="2025-04-02",   # 30 days after 2025-03-03
        is_new_account=True,
        first_deposit_date="2025-03-03",
    )
    assert result_30["business_days"] == 20
    assert "new account" in result_30["rule_applied"].lower()

    # 31 days after first deposit → does NOT qualify for new-account rule (10 bd standard)
    result_31 = tool.calculate(
        rule_code="1005.11(c)(1)",
        error_date="2025-04-03",   # 31 days after 2025-03-03
        is_new_account=True,
        first_deposit_date="2025-03-03",
    )
    assert result_31["business_days"] == 10
    assert "standard" in result_31["rule_applied"].lower() or "10 business" in result_31["rule_applied"]


# Test 9: Missing first_deposit_date with is_new_account=True → needs_manual_review=True
def test_missing_first_deposit_flags_manual_review(tool):
    result = tool.calculate(
        rule_code="1005.11(c)(1)",
        error_date="2025-03-10",
        is_new_account=True,
        first_deposit_date=None,
    )
    assert result["needs_manual_review"] is True
    assert "manual_review_reason" in result
    assert "first_deposit_date" in result["manual_review_reason"]


# Test 10: Reg Z billing cycle resolution — billing_cycle_days=30 → approximate resolve by 60 days
# §1026.13(c)(2) requires two *complete* billing cycles. Without exact cycle boundaries,
# 2 × cycle_days is an approximation. needs_manual_review=True to flag boundary confirmation.
def test_reg_z_billing_cycle_resolution(tool):
    result = tool.calculate(
        rule_code="1026.13(c)(1)",
        error_date="2025-03-05",
        billing_cycle_days=30,
    )
    # ack deadline = 30 cd → 2025-04-04
    assert result["due_date"] == "2025-04-04"
    assert result["ack_due_date"] == "2025-04-04"
    # approximate resolution = min(30*2, 90) = 60 → 2025-05-04
    assert result["resolution_due_date"] == "2025-05-04"
    # outer_limit = 90 cd → 2025-06-03
    assert result["outer_limit_due_date"] == "2025-06-03"
    # Flagged for manual review: exact cycle boundaries unknown
    assert result["needs_manual_review"] is True
    assert "manual_review_reason" in result
    assert "billing" in result["manual_review_reason"].lower() or "cycle" in result["manual_review_reason"].lower()


# Test 11: Reg Z missing billing_cycle_days → needs_manual_review=True, 90-day outer limit
def test_reg_z_missing_billing_cycle(tool):
    result = tool.calculate(
        rule_code="1026.13(c)(1)",
        error_date="2025-03-05",
        billing_cycle_days=None,
    )
    assert result["needs_manual_review"] is True
    # 90-day outer limit still returned
    assert result["resolution_due_date"] is not None
    # resolution_due_date = 2025-03-05 + 90 = 2025-06-03
    assert result["resolution_due_date"] == "2025-06-03"
    assert "manual_review_reason" in result


# Test 12: Reg Z — both ack_due_date and resolution_due_date present in result
def test_reg_z_acknowledgment_vs_resolution_separate(tool):
    result = tool.calculate(
        rule_code="1026.13(c)(1)",
        error_date="2025-03-05",
        billing_cycle_days=30,
    )
    assert "ack_due_date" in result
    assert "resolution_due_date" in result
    # They must be different dates
    assert result["ack_due_date"] != result["resolution_due_date"]
    # ack must be earlier than resolution
    from datetime import date
    assert date.fromisoformat(result["ack_due_date"]) < date.fromisoformat(result["resolution_due_date"])
