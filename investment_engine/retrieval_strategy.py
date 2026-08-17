"""Stratégie de récupération documentaire — intentions + domaine + debug.

Couche amont du Hybrid Search : n'altère ni Qdrant, ni embeddings, ni RRF, ni reranker.
Utilise le cadre juridique du guidage pour :
  - choisir les domaines / agents à interroger
  - enrichir la requête avec des intentions juridiques
  - journaliser le retrieval (mode debug)
"""

from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

from investment_engine.domain_detection import DOMAIN_ORDER, LegalDomain

# ---------------------------------------------------------------------------
# Mapping cadre guidage → domaines (ordre = priorité d'interrogation)
# ---------------------------------------------------------------------------

# Domaines ordonnés : le premier est le signal fort
_CADRE_TO_DOMAINS: Dict[str, List[LegalDomain]] = {
    "exchange": ["exchange", "finance"],
    "investment": ["investment", "finance"],
    "company": ["company", "investment", "finance", "exchange"],
    "import": ["exchange", "investment", "finance"],
    "employment": ["finance"],
    "student": ["finance", "exchange"],
    "fiscal": ["finance"],
    "personal_fiscal": ["finance"],
    "business_fiscal": ["finance"],
    "tourism": ["investment", "finance"],
    "vat": ["finance"],
    "export": ["investment", "finance"],
    "all": ["finance", "exchange"],
    "unknown": ["finance", "exchange"],
}

_CADRE_INTENT_PHRASES: Dict[str, List[str]] = {
    "exchange": [
        "code des changes",
        "transfert de devises",
        "compte en devises",
        "rapatriement de fonds",
        "autorisation de change",
        "Tunisien résidant à l'étranger opérations de change",
    ],
    "investment": [
        "loi de l'investissement",
        "avantages investissement",
        "primes d'investissement",
        "incitations fiscales investissement",
        "décret d'application investissement",
    ],
    "company": [
        "création d'entreprise",
        "constitution de société",
        "code des sociétés commerciales",
        "immatriculation registre de commerce",
        "formalités administratives société",
        "statuts capital gérance",
        "loi de l'investissement",
        "primes PME",
    ],
    "import": [
        "importation de biens",
        "droits de douane",
        "importation équipements",
        "code des changes importation",
    ],
    "employment": [
        "avantages fiscaux TRE",
        "fiscalité salarié Tunisien résidant à l'étranger",
        "revenus de source étrangère",
        "régime fiscal TRE",
        "imposition revenus salariaux non-résident",
    ],
    "student": [
        "études à l'étranger",
        "allocation études",
        "transfert devises études",
        "avantages fiscaux étudiant",
    ],
    "fiscal": [
        "avantages fiscaux",
        "fiscalité personnelle",
        "loi de finances",
        "exonération fiscale",
        "régime fiscal TRE",
    ],
    "personal_fiscal": [
        "avantages fiscaux personnels",
        "fiscalité personne physique",
        "loi de finances TRE",
        "abattement fiscal",
    ],
    "business_fiscal": [
        "avantages fiscaux PME",
        "impôt sur les sociétés",
        "régime fiscal entreprise",
        "création d'entreprise avantages fiscaux",
        "loi de finances sociétés",
    ],
    "tourism": [
        "projet touristique",
        "incitations tourisme",
        "investissement hôtelier",
    ],
    "vat": [
        "exonération TVA",
        "suspension de TVA",
        "régime TVA",
    ],
    "export": [
        "entreprise exportatrice",
        "avantages export",
        "totalement exportatrice",
    ],
    "all": [
        "avantages Tunisien résidant à l'étranger",
        "régime fiscal TRE",
        "code des changes TRE",
        "exonération douanière FCR importation véhicule",
        "avantages fiscaux personnels TRE",
    ],
    # Architecture I07 / D5: no unconditional "avantages juridiques" prior.
    "unknown": [
        "dispositions applicables",
    ],
}


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


def resolve_cadre_key(guidance_answers: Optional[Dict[str, str]] = None) -> str:
    """Déduit la clé de cadre depuis les réponses d'entretien."""
    answers = dict(guidance_answers or {})
    raw = (
        answers.get("cadre_juridique_choix")
        or answers.get("cadre_juridique")
        or answers.get("situation_tre")
        or answers.get("situation_economique")
        or answers.get("domaine_juridique")
        or ""
    )
    rn = _normalize(raw)
    if not rn:
        # Indices secondaires
        if answers.get("transfert_objectif") or answers.get("exchange_compte_devises"):
            return "exchange"
        if answers.get("import_type_materiel") or answers.get("import_projet"):
            return "import"
        if answers.get("project_type") or answers.get("regional_development_zone"):
            return "investment"
        if answers.get("revenus_etrangers") or answers.get("fiscalite_salarie"):
            return "employment"
        if answers.get("nature_etudes") or answers.get("paiement_devises"):
            return "student"
        return "unknown"

    if "tous" in rn and "avantage" in rn:
        return "all"
    if "change" in rn or "devise" in rn or "transfert" in rn:
        return "exchange"
    if "invest" in rn:
        return "investment"
    # Fiscalité des entreprises / PME / investissement avant personal_fiscal et avant company générique
    if ("fiscal" in rn or "impot" in rn) and any(
        token in rn
        for token in (
            "entreprise",
            "pme",
            "societe",
            "startup",
            "sarl",
            "suarl",
            "entrepreneur",
            "investisseur",
            "investir",
            "investissement",
            "projet",
            "exportateur",
            "industrie",
        )
    ):
        return "business_fiscal"
    if "creation" in rn or ("entreprise" in rn and "salari" not in rn):
        return "company"
    if "import" in rn or "douane" in rn:
        return "import"
    if "salari" in rn or "profession" in rn:
        return "employment"
    if "tva" in rn or "taxe sur la valeur" in rn:
        return "vat"
    if "personnel" in rn or "salarie" in rn or "patrimoine" in rn or "revenu personnel" in rn:
        return "personal_fiscal"
    if "fiscal" in rn or "impot" in rn:
        return "vat" if "tva" in rn else "fiscal"
    if "export" in rn:
        return "export"
    if "tourist" in rn or "hotel" in rn:
        return "tourism"
    return "unknown"


def _profile_intent_phrases(question: str, answers: Dict[str, str]) -> List[str]:
    """Intentions dérivées du profil / réponses (TRE, revenus, etc.)."""
    phrases: List[str] = []
    qn = _normalize(question)
    joined = _normalize(" ".join(str(v) for v in answers.values() if v))

    if re.search(r"\btre\b|residant.{0,20}etranger|\btun[iz]?(?:isi|s|is)?(?:ien|ein|en|ne)?s?\b.{0,30}etranger", qn) or "tre" in joined:
        phrases.append("Tunisien résidant à l'étranger")
        # Architecture I07 / D5: unconditional "avantages TRE" prior is forbidden.
        # RetrievalPlanner gates avantages phrases by speech_act × legal_object.

    rev = _normalize(answers.get("revenus_etrangers") or "")
    if rev.startswith("oui"):
        phrases.append("revenus de source étrangère")
        phrases.append("fiscalité revenus étrangers")

    fis = _normalize(answers.get("fiscalite_salarie") or "")
    if fis.startswith("oui"):
        phrases.append("fiscalité des revenus salariaux")
        phrases.append("imposition salaire TRE")

    if "salari" in joined or "profession" in joined:
        phrases.append("activité professionnelle à l'étranger")

    return phrases


@dataclass
class RetrievalStrategy:
    """DEPRECATED architectural alias — use RetrievalPlan (RetrievalPlanner SoT).

    Kept for duck-typing / type hints during migration. New code must call
    ``build_retrieval_plan`` and treat ``RetrievalPlan`` as authoritative.
    """

    cadre_key: str = "unknown"
    domains: List[LegalDomain] = field(default_factory=lambda: ["finance"])
    intentions: List[str] = field(default_factory=list)
    enriched_query: str = ""
    original_question: str = ""
    primary_domain: LegalDomain = "finance"
    force_exchange: bool = False
    force_investment: bool = False
    suppress_tre_dual_default: bool = False

    def to_debug_dict(self) -> Dict[str, Any]:
        return {
            "cadre_key": self.cadre_key,
            "domains": list(self.domains),
            "primary_domain": self.primary_domain,
            "intentions": list(self.intentions),
            "enriched_query": self.enriched_query,
            "force_exchange": self.force_exchange,
            "force_investment": self.force_investment,
            "suppress_tre_dual_default": self.suppress_tre_dual_default,
        }


def build_retrieval_strategy(
    question: str,
    guidance_answers: Optional[Dict[str, str]] = None,
    *,
    speech_act: Optional[str] = None,
    speech_act_confidence: float = 1.0,
    knowledge_state: Any = None,
    retrieval_plan: Any = None,
) -> Any:
    """Compatibility reader for the already-published RetrievalPlan.

    This function never classifies speech act and never publishes a plan.
    """
    del question, guidance_answers, speech_act, speech_act_confidence, knowledge_state
    if retrieval_plan is not None:
        return retrieval_plan
    raise ValueError("A published RetrievalPlan is required")


def apply_strategy_to_intent(
    intent: Dict[str, Any],
    strategy: Any,
    *,
    domain: Optional[LegalDomain] = None,
) -> Dict[str, Any]:
    """Injecte les signaux plan/stratégie dans l'intent lu par hybrid_search."""
    intent = dict(intent or {})
    intent["_retrieval_strategy"] = strategy.to_debug_dict()
    intentions = list(
        getattr(strategy, "intention_phrases", None)
        or getattr(strategy, "intentions", None)
        or []
    )
    intent["_retrieval_intentions"] = intentions
    intent.setdefault(
        "_original_question",
        getattr(strategy, "original_question", "") or "",
    )
    if getattr(strategy, "speech_act", None):
        intent["speech_act"] = strategy.speech_act

    effective_domain = domain or strategy.primary_domain
    if effective_domain:
        intent["legal_domain"] = effective_domain

    if effective_domain == "exchange" or strategy.force_exchange and domain is None:
        intent["is_exchange"] = True
    if effective_domain == "investment" or (
        strategy.force_investment and domain is None
    ):
        intent["_force_investment_retrieval"] = True
        intent["is_exchange"] = False
    if effective_domain == "company" or (
        strategy.cadre_key == "company" and domain is None
    ):
        intent["_force_company_retrieval"] = True
        intent["is_company_law"] = True
        intent["is_exchange"] = False
    if effective_domain == "finance":
        intent["is_exchange"] = False
        # Évite d'ajouter systématiquement les collections change pour un TRE fiscal
        if strategy.suppress_tre_dual_default:
            intent["is_tre_general"] = False

    # Tags légers dérivés des intentions (MatchAny soft — déjà supporté)
    tags = list(intent.get("tags") or [])
    for phrase in intentions[:5]:
        token = _normalize(phrase).split()
        if token and token[0] not in tags:
            tags.append(token[0])
    if tags:
        intent["tags"] = tags

    return intent


def rag_debug_enabled(verbose: bool = False) -> bool:
    env = (os.environ.get("RAG_DEBUG") or "").strip().lower()
    return verbose or env in ("1", "true", "yes", "on")


def print_rag_debug(
    strategy: RetrievalStrategy,
    *,
    intent: Optional[Dict[str, Any]] = None,
    articles: Optional[Sequence[Dict[str, Any]]] = None,
    collections: Optional[Sequence[str]] = None,
    stage: str = "",
) -> None:
    """Affiche un rapport de récupération lisible (stratégie uniquement)."""
    print("\n===== RAG DEBUG =====")
    if stage:
        print(f"Étape : {stage}")
    print(f"Cadre : {strategy.cadre_key}")
    print(f"Domaine prioritaire : {strategy.primary_domain}")
    print("Intentions :")
    for phrase in strategy.intentions or ["(aucune)"]:
        print(f"  • {phrase}")
    print(f"Requête enrichie :\n  {strategy.enriched_query}")
    print("Collections (planifiées / interrogées) :")
    cols = list(collections or [])
    if not cols and intent:
        dbg = intent.get("_debug") or {}
        cols = list(dbg.get("collections_queried") or [])
    if not cols:
        cols = [f"(domaines agents : {', '.join(strategy.domains)})"]
    for c in cols:
        print(f"  • {c}")

    if intent:
        dbg = intent.get("_debug") or {}
        print(f"Embedding query : {dbg.get('embedding_query') or '(n/a)'}")
        sub_q = dbg.get("sub_queries") or []
        if sub_q:
            print("Sous-requêtes :")
            for sq in sub_q[:8]:
                print(f"  • {sq}")
        print(
            f"Chunks récupérés (RRF) : {dbg.get('rrf_candidates_count', dbg.get('retrieved_count', 'n/a'))}"
        )
        print(
            f"Chunks rerankés : {dbg.get('reranked_count', dbg.get('after_rerank_count', 'n/a'))}"
        )

    if articles is not None:
        print(f"Chunks retenus : {len(articles)}")
        for i, art in enumerate(articles[:8], 1):
            src = (
                art.get("source")
                or art.get("law_name")
                or art.get("document")
                or art.get("collection")
                or "?"
            )
            art_no = art.get("article") or art.get("article_number") or ""
            score = art.get("rerank_score") or art.get("score") or art.get("rrf_score")
            preview = (
                art.get("chunk_text")
                or art.get("full_article_text")
                or art.get("text")
                or art.get("content")
                or ""
            )[:120].replace("\n", " ")
            why = []
            if strategy.primary_domain == "exchange" and re.search(
                r"change|devise", _normalize(str(src))
            ):
                why.append("collection change prioritaire")
            if strategy.primary_domain == "finance" and re.search(
                r"finance|lf|loi", _normalize(str(src))
            ):
                why.append("collection fiscale / LF prioritaire")
            if strategy.primary_domain == "investment" and re.search(
                r"invest", _normalize(str(src))
            ):
                why.append("collection investissement prioritaire")
            for phrase in strategy.intentions[:3]:
                if _normalize(phrase).split()[0] in _normalize(preview):
                    why.append(f"chevauche intention « {phrase} »")
                    break
            if not why:
                why.append("score retrieval / rerank")
            print(f"  [{i}] {src} {art_no} (score={score})")
            print(f"      Pourquoi retenu : {'; '.join(why)}")
            print(f"      Aperçu : {preview}…")

    if intent:
        ctx_dbg = intent.get("_rag_context_debug")
        if ctx_dbg:
            print("\n--- Contexte LLM (sélection finale) ---")
            print(f"Domaine : {ctx_dbg.get('cadre_key', strategy.cadre_key)}")
            print("Intentions :")
            for phrase in ctx_dbg.get("intentions") or strategy.intentions or ["(aucune)"]:
                print(f"  • {phrase}")
            print(f"Chunks candidats : {ctx_dbg.get('candidates_count', '?')}")
            rejected = ctx_dbg.get("rejected") or []
            evaluations = ctx_dbg.get("chunk_evaluations") or []
            if evaluations:
                print(f"\nÉvaluations chunks ({len(evaluations)}) :")
                for ev in evaluations[:20]:
                    label = ev.get("label", "?")
                    print(f"\n  [{label}]")
                    print(f"    Collection : {ev.get('collection', '?')}")
                    print(f"    Domaine : {ev.get('domain', '?')}")
                    print(f"    Profil compatible : {'Oui' if ev.get('profile_ok') else 'Non'}")
                    print(f"    Domaine compatible : {'Oui' if ev.get('domain_ok') else 'Non'}")
                    print(f"    Intentions compatibles : {'Oui' if ev.get('intentions_ok') else 'Non'}")
                    print(f"    Décision : {ev.get('decision', '?')}")
                    if ev.get("reason"):
                        print(f"    Motif : {ev.get('reason')}")
            elif rejected:
                print(f"Chunks rejetés : {len(rejected)}")
                for entry in rejected[:12]:
                    label = entry.get("label", "?")
                    reason = entry.get("reason", "?")
                    score = entry.get("score", "n/a")
                    print(f"  ✗ {label} (score={score}) — {reason}")
            else:
                print("Chunks rejetés : (aucun)")
            budget = ctx_dbg.get("budget") or {}
            if budget:
                print("Budget :")
                print(f"  Instructions : {budget.get('instructions', '?')}")
                print(f"  Question : {budget.get('question', '?')}")
                print(f"  LegalCase : {budget.get('legal_case', '?')}")
                chunks_b = budget.get("chunks", "?")
                chunks_used = budget.get("chunks_used", "?")
                print(f"  Chunks : {chunks_used} / {chunks_b}")
                total = budget.get("total", "?")
                window = budget.get("window", 4096)
                print(f"  Total : {total} / {window}")
    print("===== FIN RAG DEBUG =====\n")


def guidance_answers_from_profile(
    profile_answers: Optional[Dict[str, str]] = None,
) -> Dict[str, str]:
    """Extrait les réponses guidage depuis profile_answers (hors sentinelles)."""
    out: Dict[str, str] = {}
    for k, v in dict(profile_answers or {}).items():
        if not v or str(k).startswith("__"):
            continue
        if v in ("__pending__", "placeholder", "true", "false"):
            continue
        out[str(k)] = str(v)
    return out


def order_domains_by_strategy(
    domains: Sequence[LegalDomain],
    strategy: Any,
) -> List[LegalDomain]:
    """Réordonne / sélectionne les domaines selon la priorité plan/stratégie."""
    preferred = list(strategy.domains)
    detected = set(domains or [])
    seen: set = set()
    ordered: List[LegalDomain] = []

    # 1. Domaines du cadre guidage (signal fort)
    for d in preferred:
        if d not in seen:
            ordered.append(d)
            seen.add(d)

    # 2. Domaines détectés hors plan (secondaires)
    for d in DOMAIN_ORDER:
        if d in detected and d not in seen:
            ordered.append(d)
            seen.add(d)

    return ordered or list(strategy.domains) or ["finance"]
