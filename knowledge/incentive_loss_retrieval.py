"""Retrieval ciblé — perte / retrait des incitations et avantages."""

from __future__ import annotations

import re
from typing import Any, Dict, List

_INCENTIVE_LOSS_RE = re.compile(
    r"(?:"
    r"perd(?:re|u|ue|ent).{0,40}b[ée]n[ée]fice|"
    r"b[ée]n[ée]fice.{0,40}perd(?:re|u|ue|ent)|"
    r"retrait.{0,40}(?:incitation|avantage|prime|b[ée]n[ée]fice|fiscal)|"
    r"(?:incitation|avantage|prime|b[ée]n[ée]fice|fiscal).{0,50}retrait|"
    r"(?:avantage|incitation|prime|b[ée]n[ée]fice|fiscal).{0,50}(?:"
    r"retir|revis|redress|supprim|annul|d[ée]ch[ée]ance|caducit"
    r")|"
    r"(?:retir|revis|redress|supprim|annul|d[ée]ch[ée]ance|caducit).{0,50}(?:"
    r"avantage|incitation|prime|b[ée]n[ée]fice|fiscal"
    r")|"
    r"caducit[ée]|"
    r"privation.{0,40}(?:incitation|avantage|prime)|"
    r"cessation.{0,40}(?:incitation|avantage|prime)|"
    r"remise\s+en\s+cause.{0,40}(?:incitation|avantage|prime|fiscal)|"
    r"perte.{0,30}(?:incitation|avantage|prime|b[ée]n[ée]fice)"
    r")",
    re.I,
)

# Motifs dans le texte juridique — retrait / révision des avantages
WITHDRAWAL_TEXT_RE = re.compile(
    r"(?:"
    r"manquement|"
    r"n['’]?\s?ayant\s+pas\s+respect|"
    r"revis(?:er|e)|redress(?:er|e)|"
    r"retrait|perte|suppression|d[ée]ch[ée]ance|annulation|"
    r"remise\s+en\s+cause|caducit|privation|"
    r"non[- ]?respect|violation|"
    r"apurement"
    r")",
    re.I,
)

WITHDRAWAL_BENEFIT_CONTEXT_RE = re.compile(
    r"(?:avantage|incitation|prime|b[ée]n[ée]fice|fiscal|"
    r"attestations?|apurement|suspension\s+de\s+(?:la\s+)?taxe)",
    re.I,
)

_INCENTIVE_LOSS_SUB_QUERIES: tuple[str, ...] = (
    "retrait avantages incitations investissement",
    "perte bénéfice incitations accordées projet",
    "caducité avantages fiscaux investissement",
    "conditions retrait prime investissement",
    "sanctions non respect conditions incitation",
    "loi investissement retrait avantages",
    "privation incitations non respect obligations",
    "apurement attestations ponctuelles avantages fiscaux",
    "obligation présenter document justifiant opération avantage fiscal",
)


def is_incentive_loss_question(question: str) -> bool:
    return bool(_INCENTIVE_LOSS_RE.search(question or ""))


def incentive_loss_sub_queries() -> List[str]:
    return list(_INCENTIVE_LOSS_SUB_QUERIES)


def incentive_loss_rerank_query(question: str) -> str:
    base = (question or "").strip()
    return (
        f"{base} retrait incitations avantages caducité perte bénéfice "
        "conditions non respectées sanctions loi investissement"
    )


def apply_incentive_loss_rerank_adjustment(
    chunks: List[Dict[str, Any]],
    *,
    question: str,
    boost: float = 0.18,
    penalty: float = 0.15,
) -> List[Dict[str, Any]]:
    """Question « retrait des avantages » : boost si vocabulaire de retrait, malus sinon.

    Le malus est volontairement modéré : le chunk reste disponible en secours
    mais ne remonte plus dans le top 3 devant les articles pertinents.
    """
    if not chunks or not is_incentive_loss_question(question):
        return chunks

    adjusted: List[Dict[str, Any]] = []
    for chunk in chunks:
        c = dict(chunk)
        score = float(c.get("rerank_score") or c.get("final_score") or 0.0)
        text = " ".join(
            str(c.get(k) or "")
            for k in ("theme", "chunk_text", "full_article_text", "article_label", "title")
        )
        has_withdrawal = bool(WITHDRAWAL_TEXT_RE.search(text))
        if has_withdrawal and WITHDRAWAL_BENEFIT_CONTEXT_RE.search(text):
            score += boost
        elif not has_withdrawal:
            score -= penalty
        c["rerank_score"] = round(max(0.0, score), 4)
        adjusted.append(c)

    adjusted.sort(key=lambda x: float(x.get("rerank_score") or 0.0), reverse=True)
    return adjusted


__all__ = [
    "WITHDRAWAL_BENEFIT_CONTEXT_RE",
    "WITHDRAWAL_TEXT_RE",
    "apply_incentive_loss_rerank_adjustment",
    "is_incentive_loss_question",
    "incentive_loss_rerank_query",
    "incentive_loss_sub_queries",
]
