"""Déduplication et fusion des LegalFactEntry avant rendu."""

from __future__ import annotations

import re
import unicodedata
from typing import Iterable, List, Optional, Sequence, Tuple

from investment_engine.agents.base import LegalFactEntry
from investment_engine.domain_detection import LegalDomain, DOMAIN_ORDER


def normalize_label(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.casefold()
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


# Libellés synonymes → même clé de fusion (A + A ≈ A).
# Ne fusionner que des formulations vraiment équivalentes — jamais
# franchise véhicule ↔ exonération équipements, etc.
_LABEL_ALIASES: dict[str, str] = {
    "prime de developpement regional": "prime_developpement_regional",
    "prime de developpement regional pour les projets en zdr": "prime_developpement_regional",
    "prime d investissement pour les projets en zone de developpement regional": "prime_developpement_regional",
    "les projets implantes en zone de developpement regional beneficient d une prime de developpement regional": "prime_developpement_regional",
}

# Anciens catalogues de labels/descriptions inventés — volontairement vides.
# Le label et la description doivent rester ceux du texte juridique.
_PREFERRED_LABELS: dict[str, str] = {}
_PREFERRED_DESCRIPTIONS: dict[str, str] = {}


def _canonical_label_key(normalized_label: str) -> str:
    return _LABEL_ALIASES.get(normalized_label, normalized_label)


def fact_merge_key(entry: LegalFactEntry) -> Tuple[str, str]:
    label = normalize_label(entry.label or entry.text or "")
    # Extraire le cœur du libellé avant " : "
    if " : " in (entry.label or ""):
        label = normalize_label(entry.label.split(" : ", 1)[0])
    elif " : " in (entry.text or ""):
        label = normalize_label(entry.text.split(" : ", 1)[0])
    label = _canonical_label_key(label)
    nature = normalize_label(entry.nature or entry.fact_type or "")
    return (label, nature)


def source_belongs_to_domain(source: str, domain: LegalDomain) -> bool:
    """True si la citation relève du corpus juridique du domaine."""
    from investment_engine.legal_references import classify_citation_domain

    classified = classify_citation_domain(source)
    if classified is None:
        return False
    return classified == domain


def filter_sources_for_domain(
    sources: Sequence[str],
    domain: LegalDomain,
) -> List[str]:
    out: List[str] = []
    seen: set = set()
    for src in sources or []:
        if not source_belongs_to_domain(src, domain):
            continue
        key = normalize_label(src)
        if key in seen:
            continue
        seen.add(key)
        out.append(src)
    return out


def _merge_into(existing: LegalFactEntry, entry: LegalFactEntry, key: Tuple[str, str]) -> None:
    for d in entry.domains:
        if d not in existing.domains:
            existing.domains.append(d)
    for src in entry.sources:
        if src and src not in existing.sources:
            if any(source_belongs_to_domain(src, d) for d in existing.domains):
                existing.sources.append(src)
    for cond in entry.conditions:
        if cond and cond not in existing.conditions:
            existing.conditions.append(cond)
    for ben in entry.beneficiaries:
        if ben and ben not in existing.beneficiaries:
            existing.beneficiaries.append(ben)
    for exc in getattr(entry, "exceptions", None) or []:
        if exc and exc not in existing.exceptions:
            existing.exceptions.append(exc)

    # Ne jamais écraser par un catalogue : conserver le texte juridique le plus riche
    if entry.description and (
        not existing.description or len(entry.description) > len(existing.description or "")
    ):
        existing.description = entry.description
    if entry.label and (
        not existing.label or len(entry.label) > len(existing.label or "")
    ):
        # Préférer le libellé ancré dans le texte (souvent plus long / précis)
        if not re.search(
            r"r[ée]gime\s+pr[ée]f[ée]rentiel|importation\s+de\s+biens\s+d['']?[ée]quipement",
            entry.label,
            re.I,
        ):
            existing.label = entry.label
        elif not existing.label:
            existing.label = entry.label
    if existing.label and existing.description:
        existing.text = f"{existing.label} : {existing.description}"
    elif entry.text and (not existing.text or len(entry.text) > len(existing.text or "")):
        existing.text = entry.text

    if not existing.nature and entry.nature:
        existing.nature = entry.nature

    existing.question_score = max(existing.question_score, entry.question_score)
    existing.importance = max(existing.importance, entry.importance)
    existing.score = max(existing.score, entry.score)
    existing.relevance = existing.score
    existing.question_match = existing.question_match or entry.question_match


def merge_fact_entries(entries: Iterable[LegalFactEntry]) -> List[LegalFactEntry]:
    """Fusionne A+A → A en agrégeant domaines et sources."""
    merged: List[LegalFactEntry] = []
    index: dict = {}

    for entry in entries:
        if not entry or not (entry.label or entry.text):
            continue
        key = fact_merge_key(entry)
        if key in index:
            _merge_into(merged[index[key]], entry, key)
            continue

        clean_sources: List[str] = []
        for src in entry.sources:
            if any(source_belongs_to_domain(src, d) for d in (entry.domains or [])):
                if src not in clean_sources:
                    clean_sources.append(src)
        entry.sources = clean_sources
        entry.domains = sorted(
            list(dict.fromkeys(entry.domains)),
            key=lambda d: DOMAIN_ORDER.index(d) if d in DOMAIN_ORDER else 99,
        )
        index[key] = len(merged)
        merged.append(entry)

    return merged


def dedupe_domain_facts(
    entries: List[LegalFactEntry],
    domain: LegalDomain,
) -> List[LegalFactEntry]:
    """Déduplique et force le domaine + sources cohérentes."""
    scoped: List[LegalFactEntry] = []
    for entry in entries:
        if not entry or not entry.text:
            continue
        # Un fait mono-domaine doit rester dans son domaine
        if entry.domains and domain not in entry.domains and len(entry.domains) == 1:
            continue
        clone = LegalFactEntry(
            text=entry.text,
            domains=[domain] if len(entry.domains) <= 1 else list(entry.domains),
            sources=filter_sources_for_domain(entry.sources, domain)
            if domain in (entry.domains or [domain]) and len(entry.domains or []) <= 1
            else [
                s for s in entry.sources
                if any(source_belongs_to_domain(s, d) for d in entry.domains)
            ],
            conditions=list(entry.conditions),
            fact_type=entry.fact_type,
            category=entry.category,
            label=entry.label,
            nature=entry.nature,
            description=entry.description,
            beneficiaries=list(entry.beneficiaries),
            exceptions=list(getattr(entry, "exceptions", None) or []),
            relevance=entry.relevance,
            question_match=entry.question_match,
            question_score=entry.question_score,
            importance=entry.importance,
            score=entry.score,
        )
        if len(clone.domains) == 1:
            clone.domains = [domain]
            clone.sources = filter_sources_for_domain(entry.sources, domain)
        scoped.append(clone)
    return merge_fact_entries(scoped)
