"""
deadline_tool.py — Deterministic business-day deadline calculator.
Mocks an Azure Function / MCP tool.
In production: expose via Azure Functions + OpenAPI spec.

Regulation rules implemented:
  Reg E §1005.11(c)(1)     — 10 business days (standard investigation)
  Reg E §1005.11(c)(2)     — 45 calendar days (conditional: provisional credit required)
  Reg E §1005.11(c)(3)(i)  — 20 business days (new account: EFT within 30 cd of first deposit)
  Reg E §1005.11(c)(3)(ii) — 90 calendar days (POS transactions or new account with provisional credit)
  Reg Z §1026.13(c)(1)     — 30 calendar days acknowledge billing error
  Reg Z §1026.13(c)(2)     — 2 billing cycles (up to 90 calendar days) to resolve
"""

from __future__ import annotations
import datetime
from typing import Optional

# US Federal Holidays 2025 (OPM schedule)
US_FEDERAL_HOLIDAYS_2025 = {
    datetime.date(2025, 1, 1),    # New Year's Day
    datetime.date(2025, 1, 20),   # MLK Day
    datetime.date(2025, 2, 17),   # Presidents Day
    datetime.date(2025, 5, 26),   # Memorial Day
    datetime.date(2025, 6, 19),   # Juneteenth
    datetime.date(2025, 7, 4),    # Independence Day
    datetime.date(2025, 9, 1),    # Labor Day
    datetime.date(2025, 10, 13),  # Columbus Day
    datetime.date(2025, 11, 11),  # Veterans Day
    datetime.date(2025, 11, 27),  # Thanksgiving
    datetime.date(2025, 12, 25),  # Christmas
}

US_FEDERAL_HOLIDAYS_2026 = {
    datetime.date(2026, 1, 1),
    datetime.date(2026, 1, 19),
    datetime.date(2026, 2, 16),
    datetime.date(2026, 5, 25),
    datetime.date(2026, 6, 19),
    datetime.date(2026, 7, 4),    # Saturday — observed 7/3
    datetime.date(2026, 7, 3),    # Observed
    datetime.date(2026, 9, 7),
    datetime.date(2026, 10, 12),
    datetime.date(2026, 11, 11),
    datetime.date(2026, 11, 26),
    datetime.date(2026, 12, 25),
}

ALL_HOLIDAYS = US_FEDERAL_HOLIDAYS_2025 | US_FEDERAL_HOLIDAYS_2026


def _add_business_days(start: datetime.date, n: int) -> tuple[datetime.date, str]:
    """Walk forward n business days from start, skipping weekends & holidays."""
    current = start
    days_added = 0
    skipped_weekends = 0
    skipped_holidays = 0
    while days_added < n:
        current += datetime.timedelta(days=1)
        if current.weekday() >= 5:  # Saturday=5, Sunday=6
            skipped_weekends += 1
            continue
        if current in ALL_HOLIDAYS:
            skipped_holidays += 1
            continue
        days_added += 1
    working = (
        f"Start: {start.isoformat()} · +{n} business days · "
        f"skipped {skipped_weekends} weekend days · "
        f"skipped {skipped_holidays} federal holidays · "
        f"due: {current.isoformat()}"
    )
    return current, working


def _add_calendar_days(start: datetime.date, n: int) -> tuple[datetime.date, str]:
    due = start + datetime.timedelta(days=n)
    return due, f"Start: {start.isoformat()} · +{n} calendar days · due: {due.isoformat()}"


def _is_new_account_eligible(
    error_date: datetime.date,
    first_deposit_date: Optional[datetime.date],
) -> Optional[bool]:
    """
    Returns True if the EFT occurred within 30 calendar days of first deposit.
    Returns None if first_deposit_date is unknown (triggers manual review).
    """
    if first_deposit_date is None:
        return None
    delta = (error_date - first_deposit_date).days
    return 0 <= delta <= 30


class DeadlineTool:
    """
    Callable business-day deadline calculator.
    Equivalent to an Azure Function with OpenAPI spec or an MCP tool.
    """

    def calculate(
        self,
        rule_code: str,
        error_date: str,
        is_new_account: bool = False,
        transaction_type: Optional[str] = None,
        first_deposit_date: Optional[str] = None,
        billing_cycle_days: Optional[int] = None,
        provisional_credit_given: bool = False,
    ) -> dict:
        """
        Calculate the regulatory deadline for a complaint.

        Inputs:
          rule_code             e.g. "1005.11(c)(1)" or "1026.13(c)(1)"
          error_date            ISO date string "YYYY-MM-DD"
          is_new_account        bool — complaint-level flag
          transaction_type      e.g. "EFT", "POS", "ATM", "ACH", "PURCHASE"
          first_deposit_date    ISO date string or None — for new-account eligibility
          billing_cycle_days    int or None — Reg Z billing cycle length
          provisional_credit_given  bool — whether provisional credit was given

        Returns dict with:
          due_date, deadline_type, deadline_days, rule_applied, citation,
          working, provisional_credit_required, needs_manual_review,
          manual_review_reason (optional),
          ack_due_date (Reg Z only), resolution_due_date (Reg Z only),
          business_days (Reg E legacy), calendar_days (Reg Z legacy)
        """
        try:
            start = datetime.date.fromisoformat(error_date)
        except (ValueError, TypeError):
            start = datetime.date.today()

        # ---------------------------------------------------------------
        # Reg Z — credit card billing errors (12 CFR Part 1026)
        # ---------------------------------------------------------------
        if "1026" in rule_code:
            return self._calculate_reg_z(start, billing_cycle_days)

        # ---------------------------------------------------------------
        # Reg E — bank accounts and electronic fund transfers (12 CFR Part 1005)
        # ---------------------------------------------------------------
        if "1005" in rule_code or rule_code == "":
            return self._calculate_reg_e(
                start, rule_code, is_new_account, transaction_type,
                first_deposit_date, provisional_credit_given
            )

        # Fallback — unknown regulation code
        due_date, working = _add_business_days(start, 10)
        return {
            "due_date": due_date.isoformat(),
            "business_days": 10,
            "calendar_days": None,
            "deadline_days": 10,
            "deadline_type": "business",
            "working": working,
            "rule_applied": "Default: 10 business days",
            "citation": "N/A",
            "provisional_credit_required": False,
            "needs_manual_review": False,
        }

    # -------------------------------------------------------------------
    # Reg E calculator
    # -------------------------------------------------------------------

    def _calculate_reg_e(
        self,
        start: datetime.date,
        rule_code: str,
        is_new_account: bool,
        transaction_type: Optional[str],
        first_deposit_date_str: Optional[str],
        provisional_credit_given: bool,
    ) -> dict:
        needs_manual_review = False
        manual_review_reason = None

        # Parse first_deposit_date
        first_deposit: Optional[datetime.date] = None
        if first_deposit_date_str:
            try:
                first_deposit = datetime.date.fromisoformat(first_deposit_date_str)
            except (ValueError, TypeError):
                first_deposit = None

        # Determine new-account eligibility (calendar-day based)
        new_account_eligible = _is_new_account_eligible(start, first_deposit)
        if is_new_account and new_account_eligible is None:
            # first_deposit_date missing — flag manual review but still apply is_new_account flag
            needs_manual_review = True
            manual_review_reason = (
                "first_deposit_date is missing; new-account eligibility (§1005.11(c)(3)) "
                "cannot be verified — manual review required"
            )
            # Fall back to is_new_account flag from complaint data
            new_account_eligible = is_new_account

        is_pos = transaction_type in ("POS", "DEBIT_POS")

        # §1005.11(c)(3)(ii): 90 calendar days — POS or new-account with provisional credit
        if is_pos or (new_account_eligible and provisional_credit_given):
            due_date, working = _add_calendar_days(start, 90)
            result = {
                "due_date": due_date.isoformat(),
                "business_days": None,
                "calendar_days": 90,
                "deadline_days": 90,
                "deadline_type": "calendar",
                "working": working,
                "rule_applied": "Reg E §1005.11(c)(3)(ii) — POS/new-account with provisional credit: 90 calendar days",
                "citation": "12 CFR §1005.11(c)(3)(ii)",
                "provisional_credit_required": True,
                "needs_manual_review": needs_manual_review,
            }
            if manual_review_reason:
                result["manual_review_reason"] = manual_review_reason
            return result

        # §1005.11(c)(3)(i): 20 business days — new account
        if new_account_eligible:
            due_date, working = _add_business_days(start, 20)
            result = {
                "due_date": due_date.isoformat(),
                "business_days": 20,
                "calendar_days": None,
                "deadline_days": 20,
                "deadline_type": "business",
                "working": working,
                "rule_applied": "Reg E §1005.11(c)(3)(i) — new account: 20 business days",
                "citation": "12 CFR §1005.11(c)(3)(i)",
                "provisional_credit_required": False,
                "needs_manual_review": needs_manual_review,
            }
            if manual_review_reason:
                result["manual_review_reason"] = manual_review_reason
            return result

        # §1005.11(c)(2): 45 calendar days — provisional credit given
        if provisional_credit_given:
            due_date, working = _add_calendar_days(start, 45)
            result = {
                "due_date": due_date.isoformat(),
                "business_days": None,
                "calendar_days": 45,
                "deadline_days": 45,
                "deadline_type": "calendar",
                "working": working,
                "rule_applied": "Reg E §1005.11(c)(2) — provisional credit given: 45 calendar days",
                "citation": "12 CFR §1005.11(c)(2)",
                "provisional_credit_required": True,
                "needs_manual_review": needs_manual_review,
            }
            if manual_review_reason:
                result["manual_review_reason"] = manual_review_reason
            return result

        # §1005.11(c)(1): 10 business days — standard
        due_date, working = _add_business_days(start, 10)
        result = {
            "due_date": due_date.isoformat(),
            "business_days": 10,
            "calendar_days": None,
            "deadline_days": 10,
            "deadline_type": "business",
            "working": working,
            "rule_applied": "Reg E §1005.11(c)(1) — standard: 10 business days",
            "citation": "12 CFR §1005.11(c)(1)",
            "provisional_credit_required": False,
            "needs_manual_review": needs_manual_review,
        }
        if manual_review_reason:
            result["manual_review_reason"] = manual_review_reason
        return result

    # -------------------------------------------------------------------
    # Reg Z calculator
    # -------------------------------------------------------------------

    def _calculate_reg_z(
        self,
        start: datetime.date,
        billing_cycle_days: Optional[int],
    ) -> dict:
        needs_manual_review = False
        manual_review_reason = None

        # §1026.13(c)(1): acknowledge within 30 calendar days
        ack_due_date, ack_working = _add_calendar_days(start, 30)

        # §1026.13(c)(2): resolve within 2 billing cycles (cap at 90 calendar days)
        # §1026.13(c)(2) requires two *complete* billing cycles after the billing error
        # notice is received. Without knowing the exact cycle start/end boundaries, we
        # cannot compute the precise deadline. We use billing_cycle_days × 2 as the
        # earliest possible approximation and 90 days as the statutory outer limit.
        outer_limit_due_date, _ = _add_calendar_days(start, 90)

        if billing_cycle_days is not None:
            # Approximate: 2 × cycle length, capped at 90 days.
            # Flag as needs_manual_review because actual cycle boundaries are unknown.
            approx_resolution_days = min(billing_cycle_days * 2, 90)
            resolution_due_date, resolution_working = _add_calendar_days(start, approx_resolution_days)
            # Always flag manual review for exact boundary determination
            needs_manual_review = True
            manual_review_reason = (
                f"§1026.13(c)(2) requires two complete billing cycles after receipt of notice. "
                f"Approximate resolution deadline calculated as {billing_cycle_days}d × 2 = "
                f"{approx_resolution_days} calendar days (capped at 90). "
                f"Exact deadline requires knowledge of actual billing-cycle boundaries — manual review required."
            )
            rule_applied = (
                f"Reg Z §1026.13(c)(1)+(c)(2) — acknowledge within 30 calendar days; "
                f"resolve within two complete billing cycles (~{approx_resolution_days} calendar days, capped at 90)"
            )
            citation = "12 CFR §1026.13(c)(1) and §1026.13(c)(2)"
            assumptions = (
                f"billing_cycle_days={billing_cycle_days}; "
                f"approximate resolution = min(2×{billing_cycle_days}, 90) = {approx_resolution_days} calendar days; "
                f"exact boundary confirmation required"
            )
        else:
            # billing_cycle_days unknown — use 90-day outer limit, flag for manual review
            needs_manual_review = True
            manual_review_reason = (
                "billing_cycle_days is unknown; using 90-day outer limit per §1026.13(c)(2) — "
                "exact resolution deadline requires knowledge of billing-cycle boundaries"
            )
            approx_resolution_days = 90
            resolution_due_date = outer_limit_due_date
            resolution_working = f"Start: {start.isoformat()} · +90 calendar days · due: {outer_limit_due_date.isoformat()}"
            rule_applied = (
                "Reg Z §1026.13(c)(1)+(c)(2) — acknowledge within 30 calendar days; "
                "resolve by 90-day outer limit (billing cycle unknown)"
            )
            citation = "12 CFR §1026.13(c)(1) and §1026.13(c)(2)"
            assumptions = "billing_cycle_days unknown; 90-day outer limit applied per §1026.13(c)(2)"

        result = {
            # Primary due_date = acknowledgment (the first regulatory obligation)
            "due_date": ack_due_date.isoformat(),
            "ack_due_date": ack_due_date.isoformat(),
            "resolution_due_date": resolution_due_date.isoformat(),
            "outer_limit_due_date": outer_limit_due_date.isoformat(),
            "business_days": None,
            "calendar_days": 30,
            "deadline_days": 30,
            "deadline_type": "calendar",
            "working": ack_working + f" (ack); approximate resolution by {resolution_due_date.isoformat()}; outer limit {outer_limit_due_date.isoformat()}",
            "rule_applied": rule_applied,
            "citation": citation,
            "calculation_assumptions": assumptions,
            "provisional_credit_required": False,
            "needs_manual_review": needs_manual_review,
            "manual_review_reason": manual_review_reason,
        }
        return result
