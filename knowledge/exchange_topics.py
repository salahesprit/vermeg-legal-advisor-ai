"""Classification métier (topic) pour le droit des changes — indexation et retrieval."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

try:
    from qdrant_client.http import models as qm
except ImportError:  # pragma: no cover
    qm = None  # type: ignore

# -----------------------------------------------------------------------------
# Topics officiels
# -----------------------------------------------------------------------------
EXCHANGE_TOPICS: Tuple[str, ...] = (
    "comparaison_comptes_devise_convertible",
    "compte_devises",
    "compte_dinars_convertibles",
    "allocation_touristique",
    "allocation_affaires",
    "allocation_etudes",
    "allocation_sante",
    "importation",
    "exportation",
    "recettes_exportation",
    "rapatriement_recettes",
    "investissements_etranger",
    "investissements_tunisie",
    "transferts",
    "paiement_international",
    "intermediaire_agree",
    "autorisation_bct",
    "declaration_douaniere",
    "sanctions",
    "infraction",
    "general",
)

DEFAULT_TOPIC = "general"
MIN_TOPIC_HITS_BEFORE_BROADEN = 5

# Topics proches — élargissement progressif si le filtre strict est pauvre
TOPIC_SIMILAR: Dict[str, Tuple[str, ...]] = {
    "comparaison_comptes_devise_convertible": ("compte_devises", "compte_dinars_convertibles"),
    "recettes_exportation": ("exportation", "rapatriement_recettes"),
    "exportation": ("recettes_exportation", "rapatriement_recettes"),
    "rapatriement_recettes": ("recettes_exportation", "exportation"),
    "compte_devises": ("compte_dinars_convertibles",),
    "compte_dinars_convertibles": ("compte_devises",),
    "allocation_touristique": ("allocation_affaires",),
    "allocation_affaires": ("allocation_touristique", "allocation_etudes"),
    "allocation_etudes": ("allocation_sante", "allocation_affaires"),
    "allocation_sante": ("allocation_etudes",),
    "importation": ("paiement_international", "declaration_douaniere"),
    "paiement_international": ("importation", "transferts"),
    "transferts": ("paiement_international",),
    "investissements_etranger": ("investissements_tunisie",),
    "investissements_tunisie": ("investissements_etranger",),
    "intermediaire_agree": ("autorisation_bct",),
    "autorisation_bct": ("intermediaire_agree",),
    "declaration_douaniere": ("importation", "exportation"),
    "sanctions": ("infraction",),
    "infraction": ("sanctions",),
}

# Règles ordonnées : la première correspondance forte l'emporte (spécifique → général)
# (pattern_regex, topic, score)
_TOPIC_RULES: List[Tuple[re.Pattern, str, int]] = []

def _rule(pattern: str, topic: str, score: int = 10) -> None:
    _TOPIC_RULES.append((re.compile(pattern, re.IGNORECASE), topic, score))

# Spécifiques en premier
_rule(r"\brecettes?\s+d['']?export|\bconservation\s+(?:de\s+)?devise|\bconserver\s+(?:les\s+)?devise|\bpaiement\s+(?:recu|re[cç]u)\s+en\s+(?:dollar|devise|euro)", "recettes_exportation", 14)
_rule(r"\brapatri(?:er|ement)\s+(?:des\s+)?recettes|\brapatriement\s+(?:de\s+)?devise", "rapatriement_recettes", 13)
_rule(r"\bexportateur|\bexportateurs|\bexportation|\bexport\b", "exportation", 12)
_rule(r"\bcompte\s+convertible|\bdinars?\s+convertibles?", "compte_dinars_convertibles", 13)
_rule(r"\bcompte\s+(?:en\s+)?devise|\bcomptes?\s+en\s+devises?", "compte_devises", 12)
_rule(r"\ballocation\s+touristique|\ballocation\s+voyage|\btourisme\b", "allocation_touristique", 12)
_rule(r"\ballocation\s+professionnelle|\ballocation\s+affaires|\bmission\s+professionnelle", "allocation_affaires", 12)
_rule(r"\ballocation\s+[ée]tudes?|\b[ée]tudes?\s+[àa]\s+l['']?[ée]tranger", "allocation_etudes", 12)
_rule(r"\ballocation\s+sant[ée]|\bfrais\s+m[ée]dicaux|\bsoins?\s+[àa]\s+l['']?[ée]tranger", "allocation_sante", 12)
_rule(r"\bimporter\b|\bmachine\s+industrielle|\b[ée]quipement\s+industriel|\bmat[ée]riel\s+industriel", "importation", 12)
_rule(r"\bimportation|\bimportateur|\bimport\b|\bpayer\s+(?:un\s+)?fournisseur", "importation", 11)
_rule(r"\bpaiement\s+international|\bpaiements?\s+[àa]\s+l['']?[ée]tranger", "paiement_international", 11)
_rule(r"\binvestissement\s+[ée]tranger|\binvestissements?\s+[ée]trangers?", "investissements_etranger", 11)
_rule(r"\binvestissement\s+(?:en\s+)?tunisie|\binvestissements?\s+en\s+tunisie", "investissements_tunisie", 11)
_rule(r"\btransfert|\bvirement\s+[ée]tranger|\benvoi\s+(?:de\s+)?devise", "transferts", 11)
_rule(r"\binterm[ée]diaire\s+agr[ée][ée]|\bIA\b", "intermediaire_agree", 11)
_rule(r"\bautorisation\s+(?:de\s+la\s+)?BCT|\bautorisation\s+pr[ée]alable|\baccord\s+de\s+la\s+banque\s+centrale", "autorisation_bct", 11)
_rule(r"\bd[ée]claration\s+douani[èe]re|\bdouane\b|\bdomiciliation\s+bancaire", "declaration_douaniere", 10)
_rule(r"\bsanction|\bp[ée]nalit[ée]|\brepression|\bamende\b", "sanctions", 10)
_rule(r"\binfraction|\bcontreven|\billegalit[ée]", "infraction", 10)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", (text or "").lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text).strip()


_COMPARISON_MARKERS = re.compile(
    r"\bdiff[eé]rence|\bcompar(?:er|aison|e)\b|\bvs\b|\bdistinction|\bdiffere(?:nt|nce)\s+entre|\bentre\b",
    re.IGNORECASE,
)
_COMPTE_DEVISES = re.compile(
    r"compte\s+(?:en\s+)?devise|\bdevises?\b",
    re.IGNORECASE,
)
_COMPTE_CONVERTIBLES = re.compile(
    r"compte\s+convertible|dinars?\s+convertibles?",
    re.IGNORECASE,
)


def is_comparaison_comptes_devise_convertible(question: str) -> bool:
    """True si la question compare compte en devises et compte en dinars convertibles."""
    q = _normalize(question)
    if not _COMPARISON_MARKERS.search(q):
        return False
    return bool(_COMPTE_DEVISES.search(q) and _COMPTE_CONVERTIBLES.search(q))


_RESIDENT = re.compile(
    r"(?:personne\s+)?r[ée]sid(?:ent|ant|e|ents|antes|ente)?(?:s)?(?!\s*(?:a|à)\s+(?:l\s*['']?\s*)?etranger)",
    re.I,
)
_NON_RESIDENT = re.compile(r"(?:personne\s+)?non[- ]?r[ée]sid(?:ent|ant|e|ents|antes|ente)?(?:s)?", re.I)


def is_comparaison_resident_non_resident(question: str) -> bool:
    """Comparaison des statuts résident / non-résident (Code des changes — définitions)."""
    q = _normalize(question)
    if not _COMPARISON_MARKERS.search(q):
        return False
    if not (_RESIDENT.search(q) and _NON_RESIDENT.search(q)):
        return False
    # Exclure comparaison comptes (déjà gérée à part)
    if is_comparaison_comptes_devise_convertible(question):
        return False
    return True


_EXCHANGE_OPERATION_TOPICS = frozenset({
    "comparaison_comptes_devise_convertible",
    "comparaison_statut_resident",
    "compte_devises",
    "compte_dinars_convertibles",
    "importation",
    "exportation",
    "recettes_exportation",
    "rapatriement_recettes",
    "transferts",
    "paiement_international",
    "allocation_touristique",
    "allocation_affaires",
    "allocation_etudes",
    "allocation_sante",
    "investissements_etranger",
    "investissements_tunisie",
    "intermediaire_agree",
    "autorisation_bct",
    "declaration_douaniere",
})

_FOCUS_OPERATION_SUBTOPICS = frozenset({
    "paiement_fournisseur_import",
    "importation_equipement",
    "conservation_recettes_export",
    "rapatriement_recettes",
    "cession_recettes_export",
    "ouverture_compte_devises",
    "justificatifs_compte_devises",
    "compte_dinars_convertibles",
    "transfert_devises",
})


def is_exchange_operation_question(question: str, *, topic: Optional[str] = None) -> bool:
    """Opération de change précise — synthèse exchange, pas finance/TRE générique."""
    if is_comparaison_comptes_devise_convertible(question):
        return True
    if is_comparaison_resident_non_resident(question):
        return True

    topic = topic or detect_question_topic(question)
    if topic in _EXCHANGE_OPERATION_TOPICS:
        return True

    from knowledge.exchange_question_focus import extract_exchange_question_focus

    focus = extract_exchange_question_focus(question, topic=topic)
    return focus.subtopic in _FOCUS_OPERATION_SUBTOPICS


def _score_text(text: str) -> Dict[str, int]:
    scores: Dict[str, int] = {}
    for pattern, topic, weight in _TOPIC_RULES:
        if pattern.search(text):
            scores[topic] = scores.get(topic, 0) + weight
    return scores


def detect_chunk_topic(
    *,
    title: str = "",
    theme: str = "",
    body: str = "",
    article_label: str = "",
) -> str:
    """Détecte le topic d'un chunk à l'indexation (règles + mots-clés)."""
    combined = _normalize(f"{title} {theme} {article_label} {body}")
    scores = _score_text(combined)
    if not scores:
        return DEFAULT_TOPIC
    return max(scores.items(), key=lambda kv: kv[1])[0]


def detect_question_topic(question: str) -> str:
    """Détecte le topic principal d'une question utilisateur."""
    q = _normalize(question)

    if is_comparaison_comptes_devise_convertible(question):
        return "comparaison_comptes_devise_convertible"

    if is_comparaison_resident_non_resident(question):
        return "comparaison_statut_resident"

    # Règles question — ordre de spécificité
    question_rules: List[Tuple[str, str]] = [
        (
            r"\bconserver\s+(?:(?:les|ces|mes|la|une)\s+)?devise|\bconserver\s+.{0,40}devise|\b"
            r"devise.{0,40}(?:issues?|provenant).{0,40}export|\bconservation\s+(?:de\s+)?devise|\b"
            r"recettes?\s+d['']?export|\bpaiement\s+(?:recu|re[cç]u)\s+en\s+(?:dollar|devise|euro)",
            "recettes_exportation",
        ),
        (r"\brapatri(?:er|ement)\s+(?:des\s+)?recettes|\brapatriement\s+de\s+devise", "rapatriement_recettes"),
        (r"\bexportateur|\bexportateurs|\bje\s+suis\s+exportateur|\bexportation", "exportation"),
        (r"\bcompte\s+convertible|\bdinars?\s+convertibles?", "compte_dinars_convertibles"),
        (r"\bcompte\s+(?:en\s+)?devise|\bouvrir\s+un\s+compte", "compte_devises"),
        (r"\ballocation\s+touristique|\ballocation\s+voyage", "allocation_touristique"),
        (r"\ballocation\s+affaires|\ballocation\s+professionnelle", "allocation_affaires"),
        (r"\ballocation\s+[ée]tudes?", "allocation_etudes"),
        (r"\ballocation\s+sant[ée]|\bfrais\s+m[ée]dicaux", "allocation_sante"),
        (r"\bimportation|\bimportateur|\bpayer\s+(?:un\s+)?fournisseur", "importation"),
        (r"\bpaiement\s+international|\bpayer\s+[àa]\s+l['']?[ée]tranger", "paiement_international"),
        (r"\binvestissement\s+[ée]tranger", "investissements_etranger"),
        (r"\binvestissement\s+(?:en\s+)?tunisie", "investissements_tunisie"),
        (r"\btransfert|\btransfert\s+[àa]\s+l['']?[ée]tranger|\bvirement\s+[ée]tranger", "transferts"),
        (r"\binterm[ée]diaire\s+agr[ée][ée]", "intermediaire_agree"),
        (r"\bautorisation\s+(?:de\s+la\s+)?BCT|\bautorisation\s+pr[ée]alable", "autorisation_bct"),
        (r"\bd[ée]claration\s+douani[èe]re|\bdouane\b", "declaration_douaniere"),
        (r"\bsanction|\bp[ée]nalit[ée]", "sanctions"),
        (r"\binfraction", "infraction"),
    ]

    for pattern, topic in question_rules:
        if re.search(pattern, q, re.IGNORECASE):
            return topic

    scores = _score_text(q)
    if scores:
        return max(scores.items(), key=lambda kv: kv[1])[0]
    return DEFAULT_TOPIC


def similar_topics(topic: str) -> Tuple[str, ...]:
    return TOPIC_SIMILAR.get(topic, ())


def allowed_topics_for_question(topic: str) -> Set[str]:
    """Ensemble de topics acceptables pour le SLM."""
    allowed = {topic, DEFAULT_TOPIC}
    allowed.update(similar_topics(topic))
    return allowed


def topic_search_tiers(topic: str) -> List[Optional[Tuple[str, ...]]]:
    """Niveaux de filtrage progressif : strict → similaire → sans filtre."""
    if topic == DEFAULT_TOPIC:
        return [None]
    similar = similar_topics(topic)
    tiers: List[Optional[Tuple[str, ...]]] = [(topic,)]
    if similar:
        tiers.append((topic, *similar))
    tiers.append(None)
    return tiers


def build_qdrant_topic_filter(topics: Optional[Sequence[str]]) -> Optional[Any]:
    """Construit un filtre Qdrant sur payload.topic."""
    if qm is None or not topics:
        return None
    values = [t for t in topics if t and t != DEFAULT_TOPIC]
    if not values:
        return None
    if len(values) == 1:
        return qm.Filter(
            must=[qm.FieldCondition(key="topic", match=qm.MatchValue(value=values[0]))]
        )
    return qm.Filter(
        must=[qm.FieldCondition(key="topic", match=qm.MatchAny(any=list(values)))]
    )


def exchange_rerank_query(question: str, intent: Dict[str, Any]) -> str:
    """Enrichit la requête reranker avec le topic détecté."""
    topic = intent.get("exchange_topic") or DEFAULT_TOPIC
    if topic and topic != DEFAULT_TOPIC:
        readable = topic.replace("_", " ")
        return f"{question.strip()} {readable}".strip()
    return question


def _chunk_topic(chunk: Dict[str, Any]) -> str:
    return str(chunk.get("topic") or DEFAULT_TOPIC)


def filter_candidates_by_topic(
    candidates: List[Dict[str, Any]],
    intent: Dict[str, Any],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, str]]]:
    """Filtre post-RRF avant rerank : privilégie le topic, rejette les sujets éloignés."""
    topic = intent.get("exchange_topic")
    if not topic or topic == DEFAULT_TOPIC:
        return candidates, []

    allowed = allowed_topics_for_question(topic)
    kept: List[Dict[str, Any]] = []
    reject_log: List[Dict[str, str]] = []

    for chunk in candidates:
        chunk_topic = _chunk_topic(chunk)
        pid = str(chunk.get("point_id", ""))[:12]
        article = chunk.get("article_label", "")

        if chunk_topic in allowed:
            bonus = 0.12 if chunk_topic == topic else 0.05
            chunk = dict(chunk)
            chunk["business_bonus"] = round(float(chunk.get("business_bonus") or 0) + bonus, 4)
            chunk["final_score"] = round(
                float(chunk.get("final_score") or chunk.get("rrf_score") or 0) + bonus,
                4,
            )
            kept.append(chunk)
            continue

        # Anciens chunks sans topic : heuristique textuelle
        if chunk_topic == DEFAULT_TOPIC and not chunk.get("topic"):
            text = _normalize(
                f"{chunk.get('theme', '')} {chunk.get('chunk_text', '')[:800]}"
            )
            scores = _score_text(text)
            if topic in scores or any(t in allowed for t in scores):
                kept.append(dict(chunk))
                continue

        reject_log.append({
            "point_id": pid,
            "article": str(article),
            "action": "REJET",
            "reason": f"topic {chunk_topic} ≠ {topic} (hors sujet)",
        })

    if not kept and candidates:
        # Sécurité rappel : conserver le top RRF plutôt que zéro
        return candidates[:MIN_TOPIC_HITS_BEFORE_BROADEN], reject_log

    kept.sort(key=lambda c: c.get("final_score", c.get("rrf_score", 0)), reverse=True)
    return kept, reject_log


def filter_merged_articles_by_topic(
    articles: List[Dict[str, Any]],
    intent: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Post-rerank : le SLM ne reçoit que des articles du bon topic."""
    topic = intent.get("exchange_topic")
    if not topic or topic == DEFAULT_TOPIC or not articles:
        return articles

    allowed = allowed_topics_for_question(topic)
    filtered = [a for a in articles if _chunk_topic(a) in allowed]

    # Fallback textuel pour chunks non réindexés
    if len(filtered) < 2:
        for article in articles:
            if article in filtered:
                continue
            if not article.get("topic"):
                text = _normalize(
                    f"{article.get('theme', '')} {article.get('chunk_text', '')[:600]}"
                )
                scores = _score_text(text)
                if topic in scores or any(t in allowed for t in scores):
                    filtered.append(article)

    return filtered or articles[:1]
