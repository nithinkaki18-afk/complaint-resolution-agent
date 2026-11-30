"""
main.py — CLI entrypoint for the Complaint Resolution AI Agent demo.
Usage:
  python main.py                  # run all 5 sample complaints
  python main.py --id CFPB-1001   # run a single complaint
  python main.py --qa             # run the knowledge-base Q&A demo
"""

from __future__ import annotations
import sys
# Ensure UTF-8 output on Windows consoles that default to cp1252
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import asyncio
import argparse
import json
from pathlib import Path

from agent import build_kernel_auto, add_triage_function, add_resolution_function, process_complaint
from src.knowledge_base import KnowledgeBase
from src.deadline_tool import DeadlineTool
from src.guardrail import GuardrailChecker
from src.approval_flow import ApprovalFlow
from src.audit_log import AuditLog
from src.tracer import Tracer

DATA_DIR = Path(__file__).parent / "data"
COMPLAINTS_FILE = DATA_DIR / "sample_complaints.json"


def print_case_record(case: dict) -> None:
    sep = "-" * 70
    print(f"\n{sep}")
    print(f"  CASE RECORD: {case.get('complaint_id', 'N/A')}")
    print(sep)
    if case.get("status") == "BLOCKED":
        print(f"  [BLOCKED]  STATUS: BLOCKED -- {case.get('reason')}")
        print(sep)
        return
    print(f"  Product       : {case.get('product')}")
    print(f"  Issue         : {case.get('issue')}")
    print(f"  Risk Level    : {case.get('risk_level')}")
    print(f"  Rule Cited    : {case.get('rule_cited')} ({case.get('rule_source', '')})")
    print(f"  Rule URL      : {case.get('rule_url')}")
    print(f"  Due Date      : {case.get('due_date')}")
    print(f"  Deadline Calc : {case.get('deadline_working')}")
    print(f"\n  Draft Reply:\n  {case.get('draft_reply', '')}")
    print(f"\n  Approval      : {case.get('approval_status')}")
    if case.get("reviewer"):
        print(f"  Reviewer      : {case.get('reviewer')}")
    print(f"  Status        : {case.get('status')}")
    print(sep)


async def run_pipeline(complaint_ids: list[str] | None = None) -> None:
    complaints = json.loads(COMPLAINTS_FILE.read_text())
    if complaint_ids:
        complaints = [c for c in complaints if c["complaint_id"] in complaint_ids]

    kernel = build_kernel_auto()
    add_triage_function(kernel)
    add_resolution_function(kernel)

    kb = KnowledgeBase()
    deadline_tool = DeadlineTool()
    guardrail = GuardrailChecker()
    approval_flow = ApprovalFlow()
    audit = AuditLog()
    tracer = Tracer()

    import os
    mock_mode = os.getenv("USE_MOCK_LLM", "false").lower() == "true"
    mode_label = "OFFLINE / Mock LLM" if mock_mode else "Live LLM"
    print(f"\n{'='*70}")
    print(f"  Complaint Resolution AI Agent — Microsoft Stack Demo  [{mode_label}]")
    print(f"{'='*70}")
    print(f"  Processing {len(complaints)} complaint(s)...\n")

    for complaint in complaints:
        print(f"\n>>  Processing {complaint['complaint_id']}: {complaint['narrative'][:80]}...")
        case = await process_complaint(
            complaint, kernel, kb, deadline_tool, guardrail, approval_flow, audit, tracer
        )
        print_case_record(case)
        tracer.print_trace(complaint["complaint_id"])

    print(f"\n[OK]  Audit log written -> audit_log.jsonl")
    print(f"[OK]  Trace log written -> trace_log.jsonl")
    print(f"\n  Audit log contents:")
    for row in AuditLog().read_all():
        print(f"  {row}")


def run_qa_demo() -> None:
    """Demonstrate the knowledge-base Q&A (Part A done-when check)."""
    kb = KnowledgeBase()
    questions = [
        "How long does the bank have to investigate an account error?",
        "What are the billing error rules for credit cards?",
        "What is the deadline for a new account transfer dispute?",
    ]
    print(f"\n{'='*70}")
    print("  Knowledge Base Q&A Demo (Azure AI Search mock)")
    print(f"{'='*70}")
    for q in questions:
        results = kb.search(q)
        print(f"\n  Q: {q}")
        for r in results:
            print(f"  → {r['paragraph_id']} | {r['source_url']}")
            print(f"     \"{r['text'][:120]}...\"")


async def main() -> None:
    parser = argparse.ArgumentParser(description="Complaint Resolution AI Agent Demo")
    parser.add_argument("--id", help="Run a specific complaint by ID (e.g. CFPB-1001)")
    parser.add_argument("--qa", action="store_true", help="Run knowledge-base Q&A demo")
    args = parser.parse_args()

    if args.qa:
        run_qa_demo()
    elif args.id:
        await run_pipeline(complaint_ids=[args.id])
    else:
        await run_pipeline()


if __name__ == "__main__":
    asyncio.run(main())
