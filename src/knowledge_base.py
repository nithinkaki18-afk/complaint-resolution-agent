"""
knowledge_base.py — Mocks Azure AI Search vector + keyword retrieval.
In production: replace with azure-search-documents SDK calls.
"""

from __future__ import annotations
import json
from pathlib import Path

KB_PATH = Path(__file__).parent.parent / "data" / "knowledge_base.json"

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


class KnowledgeBase:
    """Mock of Azure AI Search — loads regulation chunks from JSON."""

    def __init__(self):
        with open(KB_PATH) as f:
            self._chunks: list[dict] = json.load(f)

    def retrieve(self, product: str, narrative: str) -> dict | None:
        """
        Return the most relevant regulation chunk.
        Routing: credit_card → Reg Z; bank_account / money_transfer → Reg E.
        """
        target_product_type = PRODUCT_ROUTING.get(product, "bank_account")

        # Filter to the right regulation
        candidates = [c for c in self._chunks if c["product_type"] == target_product_type]
        if not candidates:
            return None

        # Simple keyword scoring (replaces vector cosine similarity)
        narrative_lower = narrative.lower()
        scored = []
        for chunk in candidates:
            score = sum(1 for kw in KEYWORD_SIGNALS.get(product, []) if kw in narrative_lower)
            # Boost chunks whose text overlaps with the narrative
            overlap = sum(1 for word in narrative_lower.split() if word in chunk["text"].lower())
            scored.append((score + overlap * 0.1, chunk))

        scored.sort(key=lambda x: x[0], reverse=True)
        return scored[0][1] if scored else candidates[0]

    def search(self, query: str) -> list[dict]:
        """Full-text search across all chunks (for standalone Q&A)."""
        query_lower = query.lower()
        scored = []
        for chunk in self._chunks:
            score = sum(1 for word in query_lower.split() if word in chunk["text"].lower())
            if score > 0:
                scored.append((score, chunk))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [c for _, c in scored[:3]]
