"""
knowledge_base.py — Mocks Azure AI Search vector + keyword retrieval.
In production: replace with azure-search-documents SDK calls.
"""

from __future__ import annotations
import json
from pathlib import Path

KB_PATH = Path(__file__).parent.parent / "data" / "knowledge_base.json"

# Map product to regulation number — strict routing: credit_card → Reg Z, others → Reg E
PRODUCT_TO_REGULATION = {
    "credit_card": "1026",
    "bank_account": "1005",
    "money_transfer": "1005",
}

PRODUCT_ROUTING = {
    "credit_card": "credit_card",
    "bank_account": "bank_account",
    "money_transfer": "bank_account",   # Reg E covers transfers too
}

KEYWORD_SIGNALS = {
    "credit_card": ["credit card", "billing", "statement", "charge"],
    "bank_account": ["checking", "savings", "account", "deposit", "atm", "transfer", "eft"],
    "money_transfer": ["transfer", "wire", "mobile", "ach", "remittance"],
}

# Keywords that indicate an EFT/unauthorised-transfer complaint (Reg E coverage)
_EFT_KEYWORDS = {
    "unauthori", "transfer", "eft", "electronic", "mobile transfer",
    "wire", "ach", "remittance", "not received", "never arrived",
    "didn't authorise", "didn't authorize", "unauthorized",
}

# Keywords for a pure fee complaint (not an EFT — may need manual review)
_FEE_KEYWORDS = {"fee", "atm fee", "overdraft", "charge fee", "monthly fee", "service fee"}


def _is_fee_only_complaint(narrative: str, product: str) -> bool:
    """
    Return True if the narrative describes a pure fee dispute on a bank account
    with no EFT/unauthorised element. These are NOT automatically covered by Reg E
    and require manual review.
    """
    if product not in ("bank_account", "money_transfer"):
        return False
    lower = narrative.lower()
    has_fee = any(kw in lower for kw in _FEE_KEYWORDS)
    has_eft = any(kw in lower for kw in _EFT_KEYWORDS)
    return has_fee and not has_eft


class KnowledgeBase:
    """Mock of Azure AI Search — loads regulation chunks from JSON."""

    def __init__(self):
        with open(KB_PATH) as f:
            self._chunks: list[dict] = json.load(f)

    def retrieve(self, product: str, narrative: str,
                 is_new_account: bool = False) -> dict | None:
        """
        Return the most relevant regulation chunk.
        Routing: credit_card → Reg Z (1026); bank_account / money_transfer → Reg E (1005).
        Fee-only complaints without EFT keywords return None (manual review signal).
        is_new_account: when True, prefer the new-account exception paragraph.

        NOTE: Use retrieve_by_citation() after the deadline tool has run to get the
        paragraph that exactly matches the applied citation.
        """
        # Fee-only complaints: not automatically covered by Reg E
        if _is_fee_only_complaint(narrative, product):
            return None

        target_regulation = PRODUCT_TO_REGULATION.get(product, "1005")
        target_product_type = PRODUCT_ROUTING.get(product, "bank_account")

        # Filter to the correct regulation FIRST (Reg Z for credit_card, Reg E for others)
        candidates = [
            c for c in self._chunks
            if c.get("regulation") == target_regulation
            and c["product_type"] == target_product_type
            and c.get("deadline_days") is not None   # only retrieve actionable deadline rules
        ]
        if not candidates:
            return None

        # Simple keyword scoring (replaces vector cosine similarity)
        narrative_lower = narrative.lower()
        scored = []
        for chunk in candidates:
            score = sum(1 for kw in KEYWORD_SIGNALS.get(product, []) if kw in narrative_lower)
            # Boost chunks whose text overlaps with the narrative
            overlap = sum(1 for word in narrative_lower.split() if word in chunk["text"].lower())
            # Prefer new-account paragraphs when is_new_account=True
            new_acct_boost = 2.0 if (is_new_account and chunk.get("is_new_account_exception")) else 0.0
            # Prefer standard paragraphs when is_new_account=False
            std_boost = 1.0 if (not is_new_account and not chunk.get("is_new_account_exception")) else 0.0
            scored.append((score + overlap * 0.1 + new_acct_boost + std_boost, chunk))

        scored.sort(key=lambda x: x[0], reverse=True)
        return scored[0][1] if scored else candidates[0]

    def retrieve_by_citation(self, citation: str, product: str) -> dict | None:
        """
        Look up the KB chunk that matches the paragraph_id extracted from a
        deadline-tool citation string (e.g. "12 CFR §1005.11(c)(3)(i)").
        Returns the first matching chunk for this product's regulation, or None.

        This is the authoritative post-deadline lookup that guarantees the
        KB paragraph cited in the response matches the rule actually applied.
        """
        if not citation or citation == "N/A":
            return None

        # Extract the bare paragraph id from "12 CFR §1005.11(c)(3)(i)"
        # Strip the "12 CFR §" prefix and any trailing whitespace
        bare = citation.replace("12 CFR §", "").replace("12 CFR", "").strip()
        # For combined citations like "§1026.13(c)(1) and §1026.13(c)(2)" take the last one
        # (the resolution deadline is the more important one to cite in the response)
        if " and §" in bare:
            bare = bare.split(" and §")[-1].strip()

        target_regulation = PRODUCT_TO_REGULATION.get(product, "1005")
        target_product_type = PRODUCT_ROUTING.get(product, "bank_account")

        for chunk in self._chunks:
            if (chunk.get("paragraph_id") == bare
                    and chunk.get("regulation") == target_regulation
                    and chunk["product_type"] == target_product_type):
                return chunk

        # Fallback: if no exact match, return any chunk with that paragraph_id
        for chunk in self._chunks:
            if chunk.get("paragraph_id") == bare:
                return chunk

        return None

    def search(self, query: str, regulation: str | None = None) -> list[dict]:
        """
        Full-text search across all chunks (for standalone Q&A).
        Optional regulation filter: "1005" or "1026".
        """
        query_lower = query.lower()
        scored = []
        for chunk in self._chunks:
            if regulation and chunk.get("regulation") != regulation:
                continue
            score = sum(1 for word in query_lower.split() if word in chunk["text"].lower())
            if score > 0:
                scored.append((score, chunk))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [c for _, c in scored[:3]]
