from __future__ import annotations

import re
from typing import Any, Dict, Optional


_EXCHANGE_OBJECTS = {"compte_devises", "change", "importation"}
_FINANCE_OBJECTS = {
    "fiscal",
    "business_fiscal",
    "revenu",
    "tva",
    "exoneration",
    "avantages",
}
_INVESTMENT_OBJECTS = {"investissement", "prime"}


def _clean_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def _ensure_question_mark(text: str, original: str) -> str:
    t = _clean_whitespace(text)
    if not t:
        return original
    if "?" in original and not t.endswith("?"):
        return t + "?"
    return t


def build_focus_scoped_query(
    original_question: str,
    knowledge_state: Any,
    context: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Build a focus-scoped retrieval query text.

    Rules:
    - Never mutates KnowledgeState.
    - Preserve user wording where possible.
    - Remove off-focus legal-topic lexical markers via targeted patterns.
    - Keep the selected legal_object focus explicit when possible.
    """

    lo = getattr(knowledge_state, "legal_object", None) or getattr(
        knowledge_state, "objet_demande", None
    )
    if not lo:
        return (original_question or "").strip()

    q = original_question or ""
    q0 = q

    # Lexical removal patterns are intentionally small + targeted.
    # This is a query-scoping helper, not a full NLP parser.
    exchange_removals = [
        r"\bcompte(s)?\s+en\s+devises\b",
        r"\bcompte(s)?\s+en\s+devise(s)?\b",
        r"\bouvrir\s+un\s+compte\b",
        r"\bdevise(s)?\b",
        r"\brapatri(e(r)?|ement)\b",
        r"\ba?utorisation\s+de\s+change\b",
        r"\bcode\s+des\s+changes\b",
        r"\btransfert(s)?\s+de\s+devises?\b",
    ]
    fiscal_removals = [
        r"\bavantages?\s+fiscaux?\b",
        r"\bfiscalit(e|é)\b",
        r"\bfiscalit(e|é)\s+des\s+revenus\b",
        r"\bexon(e|é)ration(s)?\s+fiscale(s)?\b",
        r"\bexon(e|é)ration(s)?\b",
        r"\bimpot\s+sur\s+(?:les\s+)?societes?\b",
        r"\bTVA\b",
        r"\bprimes?\b",
    ]

    if str(lo) in _EXCHANGE_OBJECTS:
        for pat in fiscal_removals:
            q = re.sub(pat, " ", q, flags=re.IGNORECASE)
        # Make focus explicit if it was phrased differently.
        # (Keep it conservative; do not rewrite the entire sentence.)
        if "compte en devises" not in q.casefold():
            # If the question already mentions “compte” but got stripped too hard, re-add focus.
            if re.search(r"\bcompte\b", q, flags=re.IGNORECASE):
                q = _clean_whitespace(q + " compte en devises")

    elif str(lo) in _FINANCE_OBJECTS or str(lo) in {"tva", "exoneration"}:
        for pat in exchange_removals:
            q = re.sub(pat, " ", q, flags=re.IGNORECASE)
        if "avantages fiscaux" not in q.casefold() and str(lo) in {"fiscal", "business_fiscal"}:
            if re.search(r"\bavantage[s]?\b", q, flags=re.IGNORECASE) or re.search(
                r"\bfiscal", q, flags=re.IGNORECASE
            ):
                q = _clean_whitespace(q + " avantages fiscaux")

    elif str(lo) in _INVESTMENT_OBJECTS:
        # Minimal protection: remove obvious exchange markers only.
        for pat in exchange_removals:
            q = re.sub(pat, " ", q, flags=re.IGNORECASE)
    else:
        return (original_question or "").strip()

    # Final cleanup
    q = _ensure_question_mark(q, q0)
    return q

