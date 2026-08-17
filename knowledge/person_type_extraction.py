"""Extraction du profil personne / bénéficiaire avant retrieval (TRE vs résident Tunisie, etc.)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal, Optional

PersonType = Literal[
    "resident_tunisia",
    "TRE",
    "non_resident",
    "investor",
    "exporter",
    "startup",
    "physical_person",
    "legal_entity",
    "unknown",
]

PersonIntent = Literal[
    "advantages", "conditions", "procedure", "comparison", "restrictions", "unknown"
]


@dataclass(frozen=True)
class PersonContext:
    person_type: PersonType
    intent: PersonIntent = "unknown"
    label: str = ""

    def to_dict(self) -> dict:
        return {
            "person_type": self.person_type,
            "intent": self.intent,
            "label": self.label,
        }


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = text.replace("’", "'").replace("‘", "'").replace("`", "'")
    return re.sub(r"\s+", " ", text.lower()).strip()


# Motif « à l'étranger » : tolère espaces/apostrophes sans confondre « à la Tunisie ».
_ABROAD_LOC_RE = r"(?:a|à)\s+(?:l\s*['’`]?\s*)?etranger"

_RESIDENT_TUNISIA_RE = re.compile(
    r"(?:"
    r"resid(?:ent|ant|e)?(?:s)?\s+(?:a|à|en)\s+(?:la\s+)?tunisie|"
    r"tunisi?en(?:ne)?s?\s+resid(?:ent|ant|e)?(?:s)?\s+(?:a|à|en)\s+(?:la\s+)?tunisie|"
    r"habitant(?:e)?s?\s+(?:a|à|en)\s+(?:la\s+)?tunisie|"
    r"viv(?:ant|e)\s+en\s+tunisie|"
    r"en\s+tunisie\s+(?:quels?|quelles?|mes\s+avantages|mes\s+droits)"
    r")",
    re.I,
)

_TRE_ABROAD_RE = re.compile(
    r"(?:"
    rf"\btre\b|"
    rf"tunisi?en(?:ne)?s?\s+resid(?:ent|ant|e)?(?:s)?\s+{_ABROAD_LOC_RE}|"
    rf"resid(?:ent|ant|e)?(?:s)?\s+{_ABROAD_LOC_RE}|"
    r"\bdiaspora\b|"
    r"expatrie(?:e|s)?|"
    r"retour\s+definitif|"
    r"non[- ]?resident\s+tunisien|"
    r"tunisien(?:ne)?s?\s+non[- ]?resident"
    r")",
    re.I,
)

_EXPORTER_RE = re.compile(
    r"\bexportateur(?:s)?\b|\bexport(?:ation|er)\b",
    re.I,
)
_INVESTOR_RE = re.compile(
    r"\binvest(?:ir|issement|isseur)\b|\bprojet\s+d['']investissement\b",
    re.I,
)
_STARTUP_RE = re.compile(r"\bstartup(?:s)?\b|\bjeune\s+entreprise\b", re.I)
_LEGAL_ENTITY_RE = re.compile(
    r"\b(?:sarl|sa\b|soci[ée]t[ée]|personne\s morale|entreprise)\b",
    re.I,
)
_ADVANTAGES_INTENT_RE = re.compile(
    r"\b(?:avantages?|droits?|benefices?|facilites?|mes\s+avantages)\b",
    re.I,
)

# Texte chunk/article évoquant le dispositif TRE (pour pénalité rerank)
_TRE_CHUNK_RE = re.compile(
    r"(?:"
    r"\btre\b|"
    rf"tunisi?en(?:ne)?s?\s+resid(?:ent|ant|e)?(?:s)?\s+{_ABROAD_LOC_RE}|"
    rf"resid(?:ent|ant|e)?(?:s)?\s+{_ABROAD_LOC_RE}|"
    r"retour\s+definitif|"
    r"non[- ]?resident\s+tunisien"
    r")",
    re.I,
)

_STARTUP_CHUNK_RE = re.compile(
    r"startup|labelis[ée]e\s+startup|compte\s+startup",
    re.I,
)

_VAGUE_TUNISIAN_ADVANTAGES_RE = re.compile(
    r"(?:"
    r"(?:avantages?|droits?).*(?:tous(?:es)?\s+les\s+)?tunisi?en(?:ne)?s?|"
    r"(?:tous(?:es)?\s+les\s+)?tunisi?en(?:ne)?s?.*(?:avantages?|droits?)|"
    r"(?:avantages?|droits?).*habitant(?:e)?s?\s+(?:de\s+)?|"
    r"habitant(?:e)?s?\s+(?:de\s+)?\w+.*(?:avantages?|droits?)|"
    r"(?:mes\s+)?(?:avantages|droits?).*parce\s+que\s+je\s+suis\s+tunisien|"
    r"parce\s+que\s+je\s+suis\s+tunisien.*(?:avantages?|droits?)"
    r")",
    re.I,
)


def is_resident_in_tunisia(question: str) -> bool:
    """True si la question précise une résidence en Tunisie (≠ TRE)."""
    norm = _normalize(question)
    
    # D'abord vérifier si TRE est explicitement mentionné (priorité)
    if _TRE_ABROAD_RE.search(norm):
        return False
    
    # Pattern explicite "en Tunisie"
    if _RESIDENT_TUNISIA_RE.search(norm):
        return True
    
    # Vérifier si la question est de nature fiscale, quantitative ou générale (pas résidence personnelle)
    if re.search(r"\b(?:taux|combien|pourcentage|bar[èe]me|tva|is\b|irpp|droits?\s+de\s+douane|loi\s+de\s+finances|code\s+des\s+societes|code\s+des\s+changes|exonerations?\s+applicables?)\b", norm, re.I):
        if not re.search(r"\b(?:je\s+suis|j['']habite|je\s+vis|je\s+reside|vivant|habitant|resident)\b", norm, re.I):
            return False

    # Vérifier si la question est de type investissement/projet (pas résidence personnelle)
    # Pattern: "hotel à <lieu>" = investissement, pas résidence personnelle
    if re.search(r"\b(?:hotel|investissement|projet|entreprise|societe|usine|centrale)\b", norm):
        # Ce n'est pas une question de résidence personnelle
        return False
    
    # Vérifier si une ville ou gouvernorat tunisien est mentionné
    try:
        from investment_engine.geo.city_extractor import extract_city_record
        from investment_engine.geo.governorate_extractor import extract_governorate
        
        # Si une ville tunisienne est détectée, c'est une résidence en Tunisie
        city_record = extract_city_record(question)
        if city_record:
            return True
        
        # Si un gouvernorat tunisien est détecté, c'est une résidence en Tunisie
        governorate = extract_governorate(question)
        if governorate:
            return True
    except Exception:
        pass
    
    # Fallback: pas de résidence en Tunisie détectée
    return False


def is_tre_person_question(question: str) -> bool:
    """True uniquement si la question vise un Tunisien résidant à l'étranger."""
    if is_resident_in_tunisia(question):
        return False
    
    norm = _normalize(question)
    
    # Pattern explicite TRE (à l'étranger littéral)
    if _TRE_ABROAD_RE.search(norm):
        return True
    
    # Recherche de "résident/habitant à/en <lieu>" où <lieu> est un pays étranger
    import re
    residence_matches = re.finditer(
        r"(?:resid(?:ent|ant|e)?(?:s)?|habit(?:e|ant|ants)?|[ée]tablis?|vi(?:s|t|vent))\s+"
        r"(?:a|à|en|au|aux)\s+"
        r"([a-zàâäéèêëïîôùûüç\s\-']{3,40})",
        norm,
        re.I
    )
    
    # Pays/régions étrangers courants
    foreign_countries = {
        "etranger", "l etranger", "letranger",  # Littéral "étranger"
        "france", "paris", "lyon", "marseille", "toulouse", "nice", "nantes", "strasbourg",
        "italie", "rome", "milan", "italia",
        "allemagne", "berlin", "munich", "cologne",
        "espagne", "madrid", "barcelone",
        "belgique", "bruxelles",
        "suisse", "geneve", "zurich",
        "canada", "quebec", "montreal", "toronto",
        "usa", "etats unis", "amerique", "new york", "washington",
        "royaume uni", "angleterre", "londres",
        "pays bas", "amsterdam", "hollande",
        "arabie saoudite", "arabie", "riyad", "djeddah",
        "emirats", "dubai", "abu dhabi",
        "qatar", "doha",
        "koweit", "kuwait",
        "libye", "tripoli", "benghazi",
        "algerie", "alger",
        "maroc", "rabat", "casablanca",
        "egypte", "le caire", "cairo",
        "turquie", "istanbul", "ankara",
    }
    
    for match in residence_matches:
        location = match.group(1).strip().lower()
        # Nettoyer les mots parasites
        location_clean = location.split()[0] if location else ""
        
        # Vérifier si c'est un pays étranger connu
        for foreign_place in foreign_countries:
            if foreign_place in location or location_clean == foreign_place:
                return True
    
    return False


def extract_person_context(question: str) -> PersonContext:
    """Profil bénéficiaire + intention principale."""
    q = question or ""
    norm = _normalize(q)

    from knowledge.exchange_topics import is_comparaison_resident_non_resident

    if is_comparaison_resident_non_resident(q):
        return PersonContext(
            person_type="unknown",
            intent="comparison",
            label="Comparaison résident / non-résident",
        )

    intent: PersonIntent = "unknown"
    if re.search(r"\b(?:difference|compar|distinction)\b", norm) and re.search(
        r"non[- ]?resident", norm, re.I,
    ) and re.search(r"(?<!\bnon[- ]?)resident", norm, re.I):
        return PersonContext(
            person_type="unknown",
            intent="comparison",
            label="Comparaison résident / non-résident",
        )

    from investment_engine.response_intent import is_procedure_form_question

    # Forme procédurale avant le sujet « avantages »
    if is_procedure_form_question(q):
        intent = "procedure"
    elif _ADVANTAGES_INTENT_RE.search(norm):
        intent = "advantages"
    if intent != "procedure" and re.search(
        r"\b(?:quels?\s+sont|quelles?\s+sont|mes)\s+(?:mes\s+)?(?:avantages|droits)\b",
        norm,
        re.I,
    ):
        intent = "advantages"

    from knowledge.incentive_loss_retrieval import is_incentive_loss_question

    # « retrait / perte des avantages » = restrictions, pas advantages
    if is_incentive_loss_question(q):
        intent = "restrictions"

    if is_resident_in_tunisia(q):
        return PersonContext(
            person_type="resident_tunisia",
            intent=intent,
            label="Personne résidant en Tunisie",
        )

    if is_tre_person_question(q):
        return PersonContext(person_type="TRE", intent=intent, label="Tunisien résidant à l'étranger (TRE)")

    if _EXPORTER_RE.search(norm):
        return PersonContext(person_type="exporter", intent=intent, label="Exportateur")

    if _STARTUP_RE.search(norm):
        return PersonContext(person_type="startup", intent=intent, label="Startup / jeune entreprise")

    from knowledge.project_profile_loader import detect_project_type, get_project_profile

    ptype = detect_project_type(q)
    if ptype and get_project_profile(ptype):
        return PersonContext(
            person_type="investor",
            intent=intent,
            label="Porteur de projet / investisseur",
        )

    if _INVESTOR_RE.search(norm):
        return PersonContext(person_type="investor", intent=intent, label="Investisseur / projet d'investissement")

    if _LEGAL_ENTITY_RE.search(norm):
        return PersonContext(person_type="legal_entity", intent=intent, label="Personne morale / entreprise")

    if re.search(r"non[- ]?resident", norm, re.I):
        return PersonContext(person_type="non_resident", intent=intent, label="Non-résident")

    if re.search(r"personne\s+physique", norm, re.I):
        return PersonContext(person_type="physical_person", intent=intent, label="Personne physique")

    return PersonContext(person_type="unknown", intent=intent, label="")


def is_resident_tunisia_general_advantages_question(question: str) -> bool:
    """Avantages/droits généraux sans statut ciblé (résident TN, tous Tunisiens, etc.)."""
    from knowledge.multi_query_retrieval import is_general_legal_question

    norm = _normalize(question)
    # Questions quantitatives, de taux, de montant ou sur des impôts spécifiques
    if re.search(
        r"\b(?:taux|montant|combien|pourcentage|bar[èe]me|plafond|d[ée]lai|tva|imp[ôo]t|"
        r"taxe\s+sur\s+la\s+valeur|is\b|irpp|droits?\s+de\s+douane|exonerations?\s+applicables?)\b",
        norm,
        re.I,
    ):
        return False

    ctx = extract_person_context(question)
    if ctx.person_type in ("TRE", "investor", "exporter", "startup"):
        return False

    norm = _normalize(question)
    has_advantages_intent = (
        ctx.intent == "advantages"
        or bool(_ADVANTAGES_INTENT_RE.search(norm))
        or is_general_legal_question(question)
    )
    if not has_advantages_intent:
        return False

    if ctx.person_type == "resident_tunisia":
        return True

    if _VAGUE_TUNISIAN_ADVANTAGES_RE.search(norm):
        return True

    if re.search(r"\b(?:mes\s+)?(?:avantages|droits)\b", norm) and re.search(
        r"\btunisien", norm, re.I,
    ):
        from knowledge.project_profile_loader import detect_project_type

        if not detect_project_type(question) and not _INVESTOR_RE.search(norm):
            return True

    return False


def chunk_mentions_tre_abroad(text: str) -> bool:
    return bool(_TRE_CHUNK_RE.search(_normalize(text)))


def chunk_mentions_startup(text: str) -> bool:
    return bool(_STARTUP_CHUNK_RE.search(_normalize(text)))


def _article_body(article: dict) -> str:
    theme = (article.get("theme") or "").strip()
    body = (article.get("full_article_text") or article.get("chunk_text") or "").strip()
    return f"{theme}. {body}".strip()


def filter_articles_for_person_type(
    articles: list,
    person_type: Optional[str],
) -> list:
    """Priorise les chunks alignés sur le profil (ex. TRE vs startup) avant synthèse."""
    if not articles or person_type != "TRE":
        return articles

    tre_matched = [
        a for a in articles
        if chunk_mentions_tre_abroad(_article_body(a))
    ]
    if tre_matched:
        return tre_matched

    non_startup = [
        a for a in articles
        if not chunk_mentions_startup(_article_body(a))
    ]
    if non_startup:
        return non_startup
    return articles


def apply_person_type_rerank_penalty(
    chunks: list,
    *,
    person_type: Optional[str],
    penalty: float = 0.40,
) -> list:
    """Ajuste le rerank selon le profil bénéficiaire (résident TN vs TRE vs startup)."""
    if not chunks or not person_type:
        return chunks

    if person_type == "resident_tunisia":
        adjusted: list = []
        for chunk in chunks:
            c = dict(chunk)
            combined = _article_body(c)
            if chunk_mentions_tre_abroad(combined):
                score = float(c.get("rerank_score") or c.get("final_score") or 0.0)
                c["rerank_score"] = score - penalty
                c["person_type_penalty"] = "tre_abroad_mismatch"
            adjusted.append(c)
        adjusted.sort(
            key=lambda x: float(x.get("rerank_score") or x.get("final_score") or 0.0),
            reverse=True,
        )
        return adjusted

    if person_type == "TRE":
        boost = 0.15
        adjusted = []
        for chunk in chunks:
            c = dict(chunk)
            combined = _article_body(c)
            score = float(c.get("rerank_score") or c.get("final_score") or 0.0)
            if chunk_mentions_startup(combined) and not chunk_mentions_tre_abroad(combined):
                c["rerank_score"] = score - penalty
                c["person_type_penalty"] = "startup_mismatch_tre"
            elif chunk_mentions_tre_abroad(combined):
                c["rerank_score"] = score + boost
                c["person_type_boost"] = "tre_match"
            adjusted.append(c)
        adjusted.sort(
            key=lambda x: float(x.get("rerank_score") or x.get("final_score") or 0.0),
            reverse=True,
        )
        return adjusted

    return chunks


ABROAD_LOCATION_RE = _ABROAD_LOC_RE


__all__ = [
    "PersonContext",
    "PersonIntent",
    "PersonType",
    "ABROAD_LOCATION_RE",
    "apply_person_type_rerank_penalty",
    "chunk_mentions_startup",
    "chunk_mentions_tre_abroad",
    "filter_articles_for_person_type",
    "extract_person_context",
    "is_resident_in_tunisia",
    "is_resident_tunisia_general_advantages_question",
    "is_tre_person_question",
]
