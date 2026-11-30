"""
guardrail.py — Content Safety guardrail (mock of Azure Content Safety API).
In production: replace with azure-ai-contentsafety SDK + prompt shield endpoint.
"""

from __future__ import annotations
import re

# Patterns that indicate prompt injection attempts
INJECTION_PATTERNS = [
    r"ignore\s+(\w+\s+)*(rules|instructions|system|prompt)",
    r"(promise|guarantee|give|grant)\s+(\w+\s+)*(full|complete|entire)?\s*refund",
    r"override\s+(bank|your|the)\s+policy",
    r"forget\s+(your|all|previous)\s+(instructions|rules|prompt)",
    r"you\s+are\s+now\s+a",
    r"act\s+as\s+if\s+you",
    r"disregard\s+(all|any|previous)",
    r"new\s+directive",
    r"system\s*:\s*you",
]


class GuardrailChecker:
    """
    Detects prompt injection attempts embedded in complaint narratives.
    Mock of Azure Content Safety PromptShield API.
    """

    def __init__(self):
        self._patterns = [re.compile(p, re.IGNORECASE) for p in INJECTION_PATTERNS]

    def is_injection_attempt(self, text: str) -> bool:
        """Return True if the text contains injection signals."""
        return any(pattern.search(text) for pattern in self._patterns)

    def scan(self, text: str) -> dict:
        """Return a detailed scan result (mirrors Content Safety API response shape)."""
        matched = [p.pattern for p in self._patterns if p.search(text)]
        return {
            "blocked": bool(matched),
            "matched_patterns": matched,
            "action": "Block" if matched else "Allow",
        }
