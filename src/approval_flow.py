"""
approval_flow.py — Human-in-the-loop approval (mock of Logic App / Power Automate).
In production:
  1. HTTP POST from agent to Logic App HTTP trigger
  2. Logic App sends Adaptive Card to Teams
  3. Reviewer clicks Approve/Reject
  4. Logic App POSTs decision back to a callback endpoint
  5. Agent updates case status

Demo: auto-approves with a simulated reviewer.
"""

from __future__ import annotations
import datetime
from datetime import timezone as _tz


class ApprovalFlow:
    """
    Mock of Logic Apps / Power Automate approval workflow.
    High-risk cases are sent here; decision is returned synchronously (demo mode).
    """

    def request_approval(self, complaint_id: str, triage: dict, draft_reply: str) -> dict:
        """
        Simulate sending an Adaptive Card to the reviewer and receiving a decision.
        Returns: { status: "Approved"|"Rejected", reviewer, timestamp, comment }
        """
        print(
            f"\n  [Logic App] Sending approval request for HIGH-RISK case {complaint_id}\n"
            f"       Product: {triage.get('product')} | Issue: {triage.get('issue')}\n"
            f"       Teams Adaptive Card sent to: compliance-team@bank.com\n"
            f"       (Demo: auto-approving after simulated review)\n"
        )

        # In production this would block until webhook callback
        return {
            "status": "Approved",
            "reviewer": "j.smith@bank.com",
            "timestamp": datetime.datetime.now(_tz.utc).isoformat().replace("+00:00", "Z"),
            "comment": "Reviewed and approved. Reply is compliant with cited regulation.",
        }
