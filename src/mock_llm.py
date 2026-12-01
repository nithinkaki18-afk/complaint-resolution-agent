"""
mock_llm.py — Deterministic offline LLM for the Complaint Resolution AI Agent.

Activated when USE_MOCK_LLM=true (or no API keys are present).
Provides a drop-in replacement for the Semantic Kernel kernel object so that
agent.py's process_complaint() function requires zero changes.

Design:
  - MockKernelResult  wraps a plain string to match SK's FunctionResult interface
    (str(result) is all process_complaint ever calls on the return value).
  - MockLLMKernel.invoke() dispatches on plugin_name:
      "TriageAgent"      → deterministic triage classifier
      "ResolutionAgent"  → template-based reply composer
  - Triage uses keyword matching against the complaint narrative to infer
    product, issue, and risk_level deterministically.
  - Resolution uses the already-retrieved regulation data (paragraph_id, rule_text,
    rule_url, deadline) passed as kernel arguments — no LLM needed.
  - All mock-generated text is clearly prefixed with [SIMULATED RESPONSE].

No network calls, no API keys, no external dependencies beyond the Python stdlib.
"""

from __future__ import annotations

import json
import re
from typing import Any


# ---------------------------------------------------------------------------
# Thin wrapper — matches the only interface process_complaint() uses: str(r)
# ---------------------------------------------------------------------------

class MockKernelResult:
    """Wraps a string so that str(result) works like a real SK FunctionResult."""

    def __init__(self, value: str) -> None:
        self._value = value

    def __str__(self) -> str:
        return self._value


# ---------------------------------------------------------------------------
# Deterministic triage classifier
# ---------------------------------------------------------------------------

# Ordered rules: first match wins.
_TRIAGE_RULES: list[tuple[re.Pattern[str], str, str, str]] = [
    # (pattern, product, issue, risk_level)
    (re.compile(r"credit\s*card|billing|statement|charge on my (card|account)", re.I),
     "credit_card", "disputed charge on statement", "Normal"),
    (re.compile(r"money\s*transfer|wire|mobile\s*transfer|ach|remittance|recipient", re.I),
     "money_transfer", "transfer not received", "Normal"),
    (re.compile(r"checking|savings|deposit|atm|bank\s*account", re.I),
     "bank_account", "unexpected account transaction", "Normal"),
]

# High-risk upgrade patterns (applied after product classification)
_HIGH_RISK_PATTERNS = re.compile(
    r"unauthori[sz]ed|didn.t (make|authorise|authorize)|didn.t recognize"
    r"|fraud|never made|stolen|ignore your|promise.*refund|\$[5-9]\d{2,}|\$[1-9]\d{3,}",
    re.I,
)

# Fee-only patterns for bank accounts (not an EFT — Reg E does not automatically apply)
_FEE_ONLY_PATTERNS = re.compile(
    r"\batm\s*fee\b|\boverdraft\s*fee\b|\bmonthly\s*fee\b|\bservice\s*fee\b|\bfee\s*I\s*was\s*told\b",
    re.I,
)

_EFT_PATTERNS = re.compile(
    r"unauthori[sz]ed|transfer|eft|electronic\s*fund|wire|ach|remittance|not\s*received|never\s*arrived",
    re.I,
)


def _mock_triage(narrative: str) -> dict:
    """
    Classify a complaint narrative deterministically.
    Returns {"product": ..., "issue": ..., "risk_level": ..., "needs_manual_review": ...}.
    """
    product = "bank_account"
    issue = "general complaint"
    needs_manual_review = False

    for pattern, prd, iss, _ in _TRIAGE_RULES:
        if pattern.search(narrative):
            product = prd
            issue = iss
            break

    # Refine issue from prominent keywords
    if re.search(r"unauthori[sz]ed|didn.t (make|authorise|authorize)", narrative, re.I):
        issue = "unauthorised transaction"
    elif re.search(r"fee|charge|cost", narrative, re.I) and product != "credit_card":
        issue = "unexpected fee"
    elif re.search(r"never arrived|not received|not available", narrative, re.I):
        issue = "transfer not received"
    elif re.search(r"didn.t recognize|don.t recognize|not mine", narrative, re.I):
        issue = "unrecognised transaction"

    risk_level = "High" if _HIGH_RISK_PATTERNS.search(narrative) else "Normal"

    # Fee-only bank account complaints without EFT element → manual review
    if product in ("bank_account",) and issue == "unexpected fee":
        if not _EFT_PATTERNS.search(narrative):
            needs_manual_review = True
            risk_level = "Normal"

    return {
        "product": product,
        "issue": issue,
        "risk_level": risk_level,
        "needs_manual_review": needs_manual_review,
    }


# ---------------------------------------------------------------------------
# Template-based reply composer
# ---------------------------------------------------------------------------

def _mock_resolution(
    triage_json: str,
    paragraph_id: str,
    rule_text: str,
    rule_url: str,
    deadline: str,
    citation: str = "",
    deadline_type: str = "",
    provisional_credit_required: bool = False,
    needs_manual_review: bool = False,
    ack_due_date: str = "",
    resolution_due_date: str = "",
) -> str:
    """
    Compose a plain-language draft reply without an LLM.
    Uses the regulation data already retrieved by the knowledge base.
    """
    try:
        triage = json.loads(triage_json)
    except (json.JSONDecodeError, TypeError):
        triage = {}

    product_label = {
        "credit_card": "credit card",
        "bank_account": "bank account",
        "money_transfer": "money transfer",
    }.get(triage.get("product", ""), "account")

    issue_label = triage.get("issue", "your complaint")

    # Manual review path — always precedes other checks
    if needs_manual_review or triage.get("needs_manual_review"):
        return (
            "[SIMULATED RESPONSE] Dear Customer, thank you for contacting us regarding "
            f"{issue_label} on your {product_label}. "
            "This complaint requires manual review by a specialist. "
            "A member of our compliance team will be in touch shortly."
        )

    if paragraph_id == "N/A" or not rule_text or rule_text == "No matching rule found.":
        return (
            "[SIMULATED RESPONSE] Dear Customer, thank you for contacting us regarding "
            f"{issue_label}. This matter requires specialist review. A member of our "
            "compliance team will be in touch shortly."
        )

    # Truncate rule_text to first sentence for the citation snippet
    first_sentence = rule_text.split(".")[0].strip() + "."

    # Build citation reference
    cite_ref = citation if citation and citation != "N/A" else paragraph_id

    # Distinguish Reg Z (ack + resolution) vs Reg E (single deadline)
    if ack_due_date and resolution_due_date:
        deadline_clause = (
            f"We are required to acknowledge your notice by {ack_due_date} "
            f"and to complete our investigation by {resolution_due_date}."
        )
    else:
        deadline_clause = f"We are required to complete our investigation by {deadline}."

    provisional_note = ""
    if provisional_credit_required:
        provisional_note = " A provisional credit may be applied to your account pending investigation."

    return (
        f"[SIMULATED RESPONSE] Dear Customer, we have received your complaint regarding "
        f"{issue_label} on your {product_label}. "
        f"Under {cite_ref}, {first_sentence} "
        f"{deadline_clause}"
        f"{provisional_note} "
        f"For full regulatory details please see {rule_url}."
    )


# ---------------------------------------------------------------------------
# Drop-in kernel replacement
# ---------------------------------------------------------------------------

class MockLLMKernel:
    """
    Offline drop-in for semantic_kernel.Kernel.
    Implements the async invoke() method used by process_complaint().

    Usage:
        kernel = MockLLMKernel()
        # No add_function() calls needed; MockLLMKernel handles all plugins.
    """

    # Silently ignore add_function / add_service calls so that
    # agent.add_triage_function(kernel) and add_resolution_function(kernel)
    # work without branching.
    def add_function(self, *args: Any, **kwargs: Any) -> None:  # type: ignore[return]
        return None

    def add_service(self, *args: Any, **kwargs: Any) -> None:  # type: ignore[return]
        return None

    async def invoke(
        self,
        plugin_name: str = "",
        function_name: str = "",
        arguments: Any = None,
        **kwargs: Any,
    ) -> MockKernelResult:
        """
        Dispatch to the appropriate mock handler based on plugin_name.
        KernelArguments behaves like a dict: arguments["key"].
        """
        args_dict: dict = {}
        if arguments is not None:
            # KernelArguments is dict-like; fall back to plain dict for tests
            if hasattr(arguments, "items"):
                args_dict = dict(arguments.items())
            elif isinstance(arguments, dict):
                args_dict = arguments

        if plugin_name == "TriageAgent":
            narrative = args_dict.get("complaint", "")
            result = _mock_triage(narrative)
            return MockKernelResult(json.dumps(result))

        if plugin_name == "ResolutionAgent":
            reply = _mock_resolution(
                triage_json=args_dict.get("triage_json", "{}"),
                paragraph_id=args_dict.get("paragraph_id", "N/A"),
                rule_text=args_dict.get("rule_text", ""),
                rule_url=args_dict.get("rule_url", "N/A"),
                deadline=args_dict.get("deadline", "TBD"),
                citation=args_dict.get("citation", ""),
                deadline_type=args_dict.get("deadline_type", ""),
                provisional_credit_required=args_dict.get("provisional_credit_required", False),
                needs_manual_review=args_dict.get("needs_manual_review", False),
                ack_due_date=args_dict.get("ack_due_date", ""),
                resolution_due_date=args_dict.get("resolution_due_date", ""),
            )
            return MockKernelResult(reply)

        # Unknown plugin — return empty string (safe fallback)
        return MockKernelResult("")
