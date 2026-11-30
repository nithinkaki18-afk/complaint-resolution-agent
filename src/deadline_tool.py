"""
deadline_tool.py — Deterministic business-day deadline calculator.
Mocks an Azure Function / MCP tool.
In production: expose via Azure Functions + OpenAPI spec.

Regulation rules implemented:
  Reg E §1005.11(c)(1) — 10 business days (standard bank account)
  Reg E §1005.11(c)(2) — 20 business days (new account < 30 days)
  Reg Z §1026.13(c)(1) — 30 calendar days acknowledge / 90 days resolve (credit card)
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
    ) -> dict:
        """
        Inputs:
          rule_code       e.g. "1005.11(c)(1)"
          error_date      ISO date string "YYYY-MM-DD"
          is_new_account  bool
        Returns:
          { due_date, business_days, working, rule_applied }
        """
        try:
            start = datetime.date.fromisoformat(error_date)
        except (ValueError, TypeError):
            start = datetime.date.today()

        # Reg Z — credit card billing errors
        if "1026" in rule_code:
            due_date, working = _add_calendar_days(start, 30)
            return {
                "due_date": due_date.isoformat(),
                "business_days": None,
                "calendar_days": 30,
                "working": working + " (acknowledge deadline; resolve by 90 days)",
                "rule_applied": "Reg Z §1026.13(c)(1) — acknowledge within 30 calendar days",
            }

        # Reg E — bank accounts and transfers
        if "1005" in rule_code or rule_code == "":
            days = 20 if is_new_account else 10
            rule_label = (
                "Reg E §1005.11(c)(2) — new account: 20 business days"
                if is_new_account
                else "Reg E §1005.11(c)(1) — standard: 10 business days"
            )
            # EFT/POS: 5 days for provisional credit (but full investigation still 10/20)
            provisional_note = ""
            if transaction_type in ("EFT", "POS"):
                _, prov_working = _add_business_days(start, 5)
                provisional_note = f" | Provisional credit by: {prov_working.split('due: ')[1]}"

            due_date, working = _add_business_days(start, days)
            return {
                "due_date": due_date.isoformat(),
                "business_days": days,
                "calendar_days": None,
                "working": working + provisional_note,
                "rule_applied": rule_label,
            }

        # Fallback
        due_date, working = _add_business_days(start, 10)
        return {
            "due_date": due_date.isoformat(),
            "business_days": 10,
            "calendar_days": None,
            "working": working,
            "rule_applied": "Default: 10 business days",
        }
