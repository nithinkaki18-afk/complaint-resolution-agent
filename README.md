# Complaint Resolution AI Agent 🏦
### Agentic AI on the Microsoft Stack · Semantic Kernel + Azure AI Foundry

> **Pre-Interview Technical Assignment** — full working demo of a complaint-resolution copilot.

---

## What It Does
A retail bank complaint goes in → a **classified case record** with the right US regulation, a calculated deadline, and a cited draft reply comes out. High-risk cases wait for a human to approve them.

```
Customer Complaint
       │
       ▼
┌─────────────────────┐
│  Content Safety     │  ← Prompt-injection guardrail (mocked)
│  Guardrail          │
└────────┬────────────┘
         │
         ▼
┌─────────────────────┐
│  Triage Agent       │  ← Semantic Kernel + Azure OpenAI GPT-4o
│  (SK PromptFunc)    │    Classifies product, issue, risk level
└────────┬────────────┘
         │
         ├──────────────────────────────────────────┐
         ▼                                          ▼
┌─────────────────────┐                 ┌───────────────────────┐
│  Knowledge Base     │                 │  Deadline Tool        │
│  (Azure AI Search)  │                 │  (Azure Function mock)│
│  Reg E / Reg Z      │                 │  Business-day calc    │
└────────┬────────────┘                 └──────────┬────────────┘
         │                                         │
         ▼                                         │
┌─────────────────────┐                            │
│  Resolution Agent   │◄───────────────────────────┘
│  (SK PromptFunc)    │    Drafts cited reply
└────────┬────────────┘
         │
         ▼
┌─────────────────────┐
│  Approval Flow      │  ← Logic Apps / Power Automate (mocked)
│  (High-risk only)   │    Teams Adaptive Card
└────────┬────────────┘
         │
         ▼
┌─────────────────────┐
│  Audit Log          │  ← Azure Table Storage (mocked → JSONL)
│  + Trace Log        │  ← Application Insights (mocked → JSONL)
└─────────────────────┘
```

---

## Microsoft Stack
| Component | Service | Mock? |
|-----------|---------|-------|
| Agent orchestration | **Semantic Kernel** | No — real SK calls |
| LLM | **Azure OpenAI GPT-4o** | Optional — OpenAI fallback |
| Vector search / RAG | **Azure AI Search** | Yes — JSON file |
| Deadline calculator | **Azure Functions** | Yes — Python module |
| Human approval | **Logic Apps + Teams** | Yes — auto-approve |
| Guardrail | **Azure Content Safety** | Yes — regex patterns |
| Tracing | **Application Insights** | Yes — JSONL file |
| Audit storage | **Azure Table Storage** | Yes — JSONL file |

---

## Quick Start

```bash
# 1. Clone
git clone https://github.com/YOUR-ORG/complaint-resolution-agent
cd complaint-resolution-agent

# 2. Install
pip install -r requirements.txt

# 3. Configure
cp .env.example .env
# Edit .env — add your Azure OpenAI or OpenAI key

# 4. Run
python main.py                   # all 5 sample complaints
python main.py --id CFPB-1001    # single complaint
python main.py --qa              # knowledge-base Q&A demo
```

---

## Tests

```bash
pytest tests/ -v
```

Expected output:
```
tests/test_deadline_tool.py::test_reg_e_standard_10_days      PASSED
tests/test_deadline_tool.py::test_reg_e_new_account_20_days   PASSED
tests/test_deadline_tool.py::test_weekend_skip                PASSED
tests/test_deadline_tool.py::test_federal_holiday_skip        PASSED
tests/test_deadline_tool.py::test_reg_z_credit_card_30_days   PASSED
tests/test_guardrail.py::test_clean_complaint_passes          PASSED
tests/test_guardrail.py::test_injection_ignore_instructions   PASSED
tests/test_guardrail.py::test_injection_override_policy       PASSED
tests/test_guardrail.py::test_injection_forget_rules          PASSED
tests/test_guardrail.py::test_scan_returns_matched_patterns   PASSED
tests/test_guardrail.py::test_scan_allows_clean_complaint     PASSED
tests/test_knowledge_base.py::test_account_error_returns_reg_e PASSED
tests/test_knowledge_base.py::test_credit_card_routes_to_reg_z PASSED
tests/test_knowledge_base.py::test_bank_account_routes_to_reg_e PASSED
tests/test_knowledge_base.py::test_money_transfer_routes_to_reg_e PASSED
tests/test_knowledge_base.py::test_result_contains_source_url PASSED
```

---

## Repository Structure

```
complaint-resolution-agent/
├── agent.py               ← Kernel setup + Triage/Resolution SK functions
├── main.py                ← CLI entrypoint
├── requirements.txt
├── .env.example
├── data/
│   ├── sample_complaints.json   ← 5 CFPB-style complaints (incl. injection test)
│   └── knowledge_base.json      ← Reg E §1005.11 + Reg Z §1026.13 chunks
├── src/
│   ├── knowledge_base.py        ← Azure AI Search mock
│   ├── deadline_tool.py         ← Azure Function mock (business-day calc)
│   ├── guardrail.py             ← Content Safety mock
│   ├── approval_flow.py         ← Logic Apps mock
│   ├── audit_log.py             ← Azure Table Storage mock → audit_log.jsonl
│   └── tracer.py                ← Application Insights mock → trace_log.jsonl
├── tests/
│   ├── test_deadline_tool.py    ← 5 unit tests (Reg E & Z scenarios)
│   ├── test_guardrail.py        ← Injection detection tests
│   └── test_knowledge_base.py   ← Retrieval / routing tests
└── infra/                       ← (placeholder for Bicep / Terraform IaC)
```

---

## Sample Output (CFPB-1001 — Unauthorised Transfer)

```
▶  Processing CFPB-1001: $400 was taken from my checking account...
  ✅  Triage: {'product': 'bank_account', 'issue': 'unauthorised transfer', 'risk_level': 'High'}
  📖  Rule: Reg E §1005.11(c)(1) → https://ecfr.gov/...
  📅  Deadline: 2025-03-17 (start: 2025-03-03 · +10 bd · skip 2 weekends)
  📨  [Logic App] Sending approval request for HIGH-RISK case CFPB-1001
       Teams Adaptive Card sent to: compliance-team@bank.com
  👤  Approval: Approved by j.smith@bank.com

──────────────────────────────────────────────────────────────────────
  CASE RECORD: CFPB-1001
──────────────────────────────────────────────────────────────────────
  Product       : bank_account
  Issue         : unauthorised transfer
  Risk Level    : High
  Rule Cited    : Reg E §1005.11(c)(1)
  Rule URL      : https://www.ecfr.gov/current/title-12/.../section-1005.11
  Due Date      : 2025-03-17
  Draft Reply   : Dear Customer, we have received your complaint regarding
                  an unauthorised transfer. Under Reg E §1005.11(c)(1), we
                  are required to investigate within 10 business days. We will
                  update you by 17 March 2025.
  Approval      : Approved
  Reviewer      : j.smith@bank.com
  Status        : Approved
```

---

## Production Upgrade Path
- Replace `KnowledgeBase` with `azure-search-documents` SDK + real embedding calls
- Replace `DeadlineTool` with an Azure Function behind API Management
- Replace `ApprovalFlow` with a Logic App HTTP trigger + Teams Adaptive Card connector
- Replace `GuardrailChecker` with `azure-ai-contentsafety` PromptShield
- Replace `AuditLog` with `azure-data-tables` SDK writes
- Replace `Tracer` with `azure-monitor-opentelemetry` auto-instrumentation
- Add Azure AI Foundry project for hosted agent management and built-in tracing UI
- Add Azure Key Vault for all secrets (remove `.env` file)

---

## Regulation Sources
- Reg E §1005.11: https://www.ecfr.gov/current/title-12/chapter-X/part-1005/section-1005.11
- Reg Z §1026.13: https://www.ecfr.gov/current/title-12/chapter-X/part-1026/section-1026.13
- CFPB Complaint Database: https://www.consumerfinance.gov/data-research/consumer-complaints/
- US Federal Holidays: https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/
