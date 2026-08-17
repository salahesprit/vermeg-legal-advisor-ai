"""RetrievalPlanner — sole writer of RetrievalPlan (Architecture §3.4, §5, §8).

Retires RetrievalStrategy as an architectural SoT. Legacy callers may still
import build_retrieval_strategy, which delegates here.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, TYPE_CHECKING

from investment_engine.domain_detection import LegalDomain
from investment_engine.retrieval_strategy import (
    _CADRE_INTENT_PHRASES,
    _CADRE_TO_DOMAINS,
    _normalize,
    _profile_intent_phrases,
    resolve_cadre_key,
)

if TYPE_CHECKING:
    from investment_engine.legal_clarification import KnowledgeState
    from investment_engine.speech_act_classifier import SpeechActResult

# Objects that imply exchange / permission framing (conflict policy CP1)
_OBJET_TO_CADRE: Dict[str, str] = {
    "compte_devises": "exchange",
    "change": "exchange",
    "importation": "import",
    "investissement": "investment",
    "prime": "investment",
    "douane": "import",
    "tva": "vat",
    "exoneration": "fiscal",
    "fiscal": "personal_fiscal",
    "business_fiscal": "business_fiscal",
    "company": "company",
    "avantages": "all",
    "revenu": "employment",
}

_OBJET_MANDATORY_KEYWORDS: Dict[str, List[str]] = {
    "compte_devises": ["compte en devises", "code des changes", "ouverture de compte"],
    "importation": ["importation", "code des changes", "droits de douane"],
    "change": ["code des changes", "transfert de devises"],
    "investissement": ["loi de l'investissement", "investissement"],
    "prime": ["primes d'investissement"],
    "exoneration": ["exonération fiscale"],
    "tva": ["TVA", "exonération TVA"],
}

# Definition questions: stay close to the notion asked — no procedural priors.
_DEFINITION_OBJET_KEYWORDS: Dict[str, List[str]] = {
    "compte_devises": ["compte en devises", "définition compte en devises"],
    "importation": ["importation", "définition importation"],
    "change": ["code des changes", "définition change"],
    "investissement": ["investissement", "définition investissement"],
    "prime": ["primes d'investissement", "définition primes"],
    "exoneration": ["exonération fiscale", "définition exonération"],
    "tva": ["TVA", "définition TVA"],
}

_PROCEDURAL_ENRICHMENT_MARKERS = frozenset(
    {
        "ouverture",
        "transfert",
        "rapatriement",
        "autorisation",
        "procedure",
        "demarche",
        "formalite",
    }
)

# Speech acts that must NOT receive avantages / generic juridiques priors
_PERMISSION_LIKE_ACTS = frozenset({"yes_no", "obligation", "eligibility"})
_PERMISSION_LIKE_OBJETS = frozenset(
    {"compte_devises", "importation", "change", "douane"}
)

_FORBIDDEN_AVANTAGES_PHRASES = frozenset(
    {
        _normalize("avantages TRE"),
        _normalize("avantages juridiques"),
        _normalize("avantages Tunisien résidant à l'étranger"),
    }
)

DEFAULT_EXPANSION_POLICY_ID = "v1_objet_speech_act_gated"


@dataclass(frozen=True)
class RetrievalPlan:
    """Immutable-after-publish retrieval plan (§4.4, I13). Sole planner output."""

    plan_id: str = ""
    expansion_policy_id: str = DEFAULT_EXPANSION_POLICY_ID
    plan_type: str = "standard"  # standard | comparison

    original_question: str = ""
    primary_query: str = ""
    speech_act: str = "factual"
    speech_act_confidence: float = 1.0

    legal_object: Optional[str] = None
    legal_topics: Tuple[str, ...] = field(default_factory=tuple)
    cadre_key: str = "unknown"
    conflict_resolved: Optional[str] = None

    domains: Tuple[LegalDomain, ...] = field(default_factory=lambda: ("finance",))
    primary_domain: LegalDomain = "finance"

    mandatory_keywords: Tuple[str, ...] = field(default_factory=tuple)
    optional_keywords: Tuple[str, ...] = field(default_factory=tuple)
    intention_phrases: Tuple[str, ...] = field(default_factory=tuple)
    parallel_queries: Tuple[str, ...] = field(default_factory=tuple)

    preferred_collections: Tuple[str, ...] = field(default_factory=tuple)
    mandatory_collections: Tuple[str, ...] = field(default_factory=tuple)
    excluded_collections: Tuple[str, ...] = field(default_factory=tuple)

    # Routing hint (Router): speech_act × legal_object × domains (/cadre), then
    # forced False when specialized-mono InvestmentExtraction is available.
    # Not a Hybrid Search / collection-selection input.
    multi_agent: bool = False
    forbid_modes: Tuple[str, ...] = field(default_factory=tuple)

    derived_search_query: str = ""

    force_exchange: bool = False
    force_investment: bool = False
    suppress_tre_dual_default: bool = False

    comparison_subjects: Tuple[str, ...] = field(default_factory=tuple)
    comparison_axes: Tuple[str, ...] = field(default_factory=tuple)

    debug: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Freeze sequence/mapping fields so the published plan cannot mutate (I13)."""
        object.__setattr__(self, "legal_topics", tuple(self.legal_topics or ()))
        object.__setattr__(self, "domains", tuple(self.domains or ()))
        object.__setattr__(self, "mandatory_keywords", tuple(self.mandatory_keywords or ()))
        object.__setattr__(self, "optional_keywords", tuple(self.optional_keywords or ()))
        object.__setattr__(self, "intention_phrases", tuple(self.intention_phrases or ()))
        object.__setattr__(self, "parallel_queries", tuple(self.parallel_queries or ()))
        object.__setattr__(
            self, "preferred_collections", tuple(self.preferred_collections or ())
        )
        object.__setattr__(
            self, "mandatory_collections", tuple(self.mandatory_collections or ())
        )
        object.__setattr__(
            self, "excluded_collections", tuple(self.excluded_collections or ())
        )
        object.__setattr__(self, "forbid_modes", tuple(self.forbid_modes or ()))
        object.__setattr__(
            self, "comparison_subjects", tuple(self.comparison_subjects or ())
        )
        object.__setattr__(self, "comparison_axes", tuple(self.comparison_axes or ()))
        dbg = dict(self.debug or {})
        provenance = dbg.get("expansion_provenance")
        if isinstance(provenance, list):
            dbg["expansion_provenance"] = tuple(
                MappingProxyType(dict(item)) if isinstance(item, dict) else item
                for item in provenance
            )
        object.__setattr__(self, "debug", MappingProxyType(dbg))

    # --- Legacy RetrievalStrategy aliases (duck-compat; Planner remains SoT) ---

    @property
    def enriched_query(self) -> str:
        return self.derived_search_query

    @property
    def intentions(self) -> List[str]:
        return list(self.intention_phrases)

    def to_debug_dict(self) -> Dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "expansion_policy_id": self.expansion_policy_id,
            "plan_type": self.plan_type,
            "cadre_key": self.cadre_key,
            "domains": list(self.domains),
            "primary_domain": self.primary_domain,
            "intentions": list(self.intention_phrases),
            "enriched_query": self.derived_search_query,
            "derived_search_query": self.derived_search_query,
            "primary_query": self.primary_query,
            "original_question": self.original_question,
            "speech_act": self.speech_act,
            "speech_act_confidence": self.speech_act_confidence,
            "legal_object": self.legal_object,
            "multi_agent": self.multi_agent,
            "forbid_modes": list(self.forbid_modes),
            "force_exchange": self.force_exchange,
            "force_investment": self.force_investment,
            "suppress_tre_dual_default": self.suppress_tre_dual_default,
            "conflict_resolved": self.conflict_resolved,
            "mandatory_keywords": list(self.mandatory_keywords),
        }


def _legal_object_from_state(state: Optional["KnowledgeState"]) -> Optional[str]:
    if state is None:
        return None
    return getattr(state, "legal_object", None) or getattr(state, "objet_demande", None)


def _implied_cadre_for_legal_object(
    legal_object: str,
    guidance_answers: Dict[str, str],
    lexical_cadre: Optional[str] = None,
) -> Optional[str]:
    implied = _OBJET_TO_CADRE.get(legal_object or "") if legal_object else None
    if legal_object == "fiscal" and implied == "personal_fiscal":
        # Category B (investor / business fiscal) vs Category A (personal fiscal)
        rn = _normalize(" ".join(str(v) for v in guidance_answers.values() if v))
        if lexical_cadre in ("business_fiscal", "investment", "company", "export") or any(
            tok in rn for tok in ("investisseur", "investir", "investissement", "projet", "entreprise", "societe", "pme", "exportateur")
        ):
            return "business_fiscal"
    return implied


def _resolve_cadre_with_conflict(
    guidance_answers: Dict[str, str],
    legal_object: Optional[str],
    *,
    lexical_cadre: Optional[str] = None,
    lexical_meta: Optional[Dict[str, Any]] = None,
) -> tuple:
    """CP1: legal_object outranks conflicting cadre answers.

    Priority (P20):
      clarification answers → question lexical (if answers unknown) → unknown
    Lexical never outranks non-unknown clarification. Objet still wins (CP1).
    """
    cadre_from_answers = resolve_cadre_key(guidance_answers)
    conflict_resolved = None
    debug_extra: Dict[str, Any] = dict(lexical_meta or {})

    if cadre_from_answers == "unknown" and lexical_cadre and lexical_cadre != "unknown":
        cadre_from_answers = lexical_cadre
        conflict_resolved = "lexical_question"
        debug_extra["lexical_applied"] = True
    else:
        debug_extra["lexical_applied"] = False

    implied = _implied_cadre_for_legal_object(
        legal_object or "", guidance_answers, lexical_cadre=lexical_cadre
    )
    if implied and cadre_from_answers not in ("unknown", implied):
        # Objet wins for planning keywords / primary framing
        cadre_key = implied
        conflict_resolved = "objet_over_cadre"
    elif implied and cadre_from_answers == "unknown":
        cadre_key = implied
        conflict_resolved = "objet_fill_unknown"
    else:
        cadre_key = cadre_from_answers
    return cadre_key, conflict_resolved, debug_extra


def _gate_phrase(
    phrase: str,
    *,
    speech_act: str,
    legal_object: Optional[str],
    low_confidence: bool,
) -> bool:
    """Return True if phrase may be kept (additive expansion allowlist)."""
    key = _normalize(phrase)
    permission_context = (
        speech_act in _PERMISSION_LIKE_ACTS
        or (legal_object in _PERMISSION_LIKE_OBJETS)
    )
    if permission_context or low_confidence:
        if key in _FORBIDDEN_AVANTAGES_PHRASES:
            return False
        if "avantage" in key and legal_object in _PERMISSION_LIKE_OBJETS:
            return False
    if speech_act in _PERMISSION_LIKE_ACTS and key in _FORBIDDEN_AVANTAGES_PHRASES:
        return False
    # Unknown cadre generic juridiques — forbidden when permission-like
    if permission_context and key == _normalize("dispositions applicables"):
        return False
    return True


def _build_forbid_modes(
    speech_act: str,
    legal_object: Optional[str],
    domains: Sequence[str],
) -> List[str]:
    forbid: List[str] = []
    if speech_act in _PERMISSION_LIKE_ACTS and legal_object in _PERMISSION_LIKE_OBJETS:
        forbid.append("tre_general_avantages")
    if speech_act == "yes_no" and legal_object == "compte_devises":
        forbid.append("tre_general_avantages")
    return forbid


def _is_definition_question(question: str) -> bool:
    """True when the question asks for a definition (not procedure / yes-no)."""
    from investment_engine.exchange_format_renderers import is_definition_question

    return is_definition_question(question or "")


_DEFINITION_TERM_RE = re.compile(
    r"(?:"
    r"qu['’]est[- ]?ce\s+qu['’]?(?:un|une|des|le|la|les|l)\s+"
    r"|qu['’]est[- ]?ce\s+que\s+"
    r"|que\s+signifie\s+(?:un|une|le|la|les|des|l['’])?\s*"
    r"|c['’]est\s+quoi\s+(?:un|une|le|la|les|des|l['’])?\s*"
    r"|d[ée]finis(?:sez)?\s+(?:un|une|le|la|les|des|l['’])?\s*"
    r"|d[ée]finition\s+(?:d['’]|de\s+(?:la\s+|l['’])?)?"
    r"|expliqu(?:e|er|ez)(?:[- ]moi)?\s+(?:ce\s+qu['’]est\s+)?"
    r"|m['’]expliqu(?:e|er)\s+(?:ce\s+qu['’]est\s+)?"
    r")"
    r"(.+?)(?:\s*\?|$)",
    re.I,
)


def _definition_term_from_question(question: str) -> Optional[str]:
    """Extract the notion being defined for lean enrichment."""
    raw = (question or "").strip()
    if not raw:
        return None
    m = _DEFINITION_TERM_RE.search(raw)
    if not m:
        m = _DEFINITION_TERM_RE.search(_normalize(raw))
    if not m:
        return None
    term = re.sub(r"\s+", " ", m.group(1)).strip(" .?,;:")
    term = re.sub(
        r"^(?:un|une|le|la|les|des|l['’]|ce\s+qu['’]est\s+)\s*",
        "",
        term,
        flags=re.I,
    ).strip()
    if len(term) < 3:
        return None
    # Keep short definitional phrases only (avoid swallowing whole clauses)
    if len(term.split()) > 8:
        term = " ".join(term.split()[:8])
    return term


def _lean_definition_keywords(
    question: str,
    legal_object: Optional[str],
) -> List[str]:
    """Build lean [notion, définition notion] for definition questions."""
    term = _definition_term_from_question(question)
    if term:
        return [term, f"définition {term}"]
    if legal_object and legal_object in _DEFINITION_OBJET_KEYWORDS:
        return list(_DEFINITION_OBJET_KEYWORDS[legal_object])
    if legal_object and legal_object in _OBJET_MANDATORY_KEYWORDS:
        head = _OBJET_MANDATORY_KEYWORDS[legal_object][0]
        return [head, f"définition {head}"]
    return []


def _phrase_is_procedural_enrichment(phrase: str) -> bool:
    tokens = set(_normalize(phrase).split())
    return bool(tokens & _PROCEDURAL_ENRICHMENT_MARKERS)


def _multi_agent_hint(
    speech_act: str,
    legal_object: Optional[str],
    domains: Sequence[str],
    forbid_modes: Sequence[str],
    cadre_key: str,
) -> bool:
    if "tre_general_avantages" in forbid_modes and speech_act in _PERMISSION_LIKE_ACTS:
        # Still multi if domains genuinely need ≥2 agents (e.g. exchange+finance)
        return len(domains) >= 2 and cadre_key in ("exchange", "import", "company", "investment")
    if cadre_key == "company":
        return True
    return len(domains) >= 2


def build_retrieval_plan(
    *,
    original_question: str,
    speech_act: str,
    speech_act_confidence: float = 1.0,
    knowledge_state: Optional["KnowledgeState"] = None,
    guidance_answers: Optional[Dict[str, str]] = None,
    expansion_policy_id: str = DEFAULT_EXPANSION_POLICY_ID,
    plan_type: str = "standard",
    primary_query_override: Optional[str] = None,
    comparison_subjects: Optional[Sequence[str]] = None,
    comparison_axes: Optional[Sequence[str]] = None,
    extraction: Any = None,
) -> RetrievalPlan:
    """Publish one RetrievalPlan for the answer turn (sole writer).

    ``multi_agent`` is derived from speech_act × legal_object × domains (and
    cadre via ``_multi_agent_hint``). When ``extraction`` is provided and marks
    a specialized mono pipeline, ``multi_agent`` is forced False.
    """
    from investment_engine.query_extraction import is_specialized_mono_extraction
    answers = {
        k: v
        for k, v in dict(guidance_answers or {}).items()
        if v and not str(k).startswith("__") and v not in ("__pending__", "placeholder")
    }
    legal_object = _legal_object_from_state(knowledge_state)
    legal_topics: List[str] = []
    if knowledge_state is not None:
        legal_topics = list(getattr(knowledge_state, "legal_topics", None) or [])
        if legal_object and legal_object not in legal_topics:
            legal_topics = [legal_object] + [t for t in legal_topics if t != legal_object]

    # P20: when clarification leaves cadre unknown, propose from question text.
    from investment_engine.question_cadre_classifier import classify_question_cadre

    lexical_proposal = classify_question_cadre(original_question or "")
    lexical_cadre = (
        lexical_proposal.cadre_key if lexical_proposal.is_actionable else None
    )
    lexical_meta = {
        "lexical_cadre_key": lexical_proposal.cadre_key,
        "lexical_confidence": lexical_proposal.confidence,
        "lexical_matched_keywords": list(lexical_proposal.matched_keywords),
    }

    cadre_key, conflict_resolved, cadre_debug = _resolve_cadre_with_conflict(
        answers,
        legal_object,
        lexical_cadre=lexical_cadre,
        lexical_meta=lexical_meta,
    )
    active_cadres: List[str] = [cadre_key]
    for topic in legal_topics:
        implied_c = (
            _implied_cadre_for_legal_object(topic, answers, lexical_cadre=lexical_cadre)
            or _OBJET_TO_CADRE.get(topic)
            or topic
        )
        if implied_c and implied_c != "unknown" and implied_c not in active_cadres:
            active_cadres.append(implied_c)

    domain_list: List[str] = []
    for c in active_cadres:
        for d in _CADRE_TO_DOMAINS.get(c, []):
            if d not in domain_list:
                domain_list.append(d)
    if not domain_list:
        domain_list = ["finance"]
    domains = tuple(domain_list)

    low_confidence = float(speech_act_confidence) < 0.7
    provenance: List[Dict[str, str]] = []

    # Company detection advisory → planner merge (detect_domains is not SoT)
    if cadre_key == "unknown":
        from investment_engine.domain_detection import is_company_law_question

        if is_company_law_question(original_question) and "company" not in domains:
            domains = ("company",) + tuple(d for d in domains if d != "company")
            for phrase in _CADRE_INTENT_PHRASES["company"]:
                if _gate_phrase(
                    phrase,
                    speech_act=speech_act,
                    legal_object=legal_object,
                    low_confidence=low_confidence,
                ):
                    provenance.append({"phrase": phrase, "rule": "company_question"})

    is_definition = _is_definition_question(original_question)
    mandatory: List[str] = []
    if is_definition:
        mandatory = _lean_definition_keywords(original_question, legal_object)
        provenance.append({"phrase": "", "rule": "definition_lean_enrichment"})
    else:
        for t in (legal_topics or ([legal_object] if legal_object else [])):
            for kw in _OBJET_MANDATORY_KEYWORDS.get(t or "", []):
                if kw not in mandatory:
                    mandatory.append(kw)
    for phrase in mandatory:
        provenance.append(
            {
                "phrase": phrase,
                "rule": "definition_objet" if is_definition else "mandatory_objet",
            }
        )

    raw_intentions: List[str] = []
    if not is_definition:
        if any(p.get("rule") == "company_question" for p in provenance):
            raw_intentions.extend(
                p["phrase"] for p in provenance if p.get("rule") == "company_question"
            )

        for c in active_cadres:
            for phrase in _CADRE_INTENT_PHRASES.get(c, []):
                if _gate_phrase(
                    phrase,
                    speech_act=speech_act,
                    legal_object=legal_object,
                    low_confidence=low_confidence,
                ):
                    if phrase not in raw_intentions:
                        raw_intentions.append(phrase)
                        provenance.append({"phrase": phrase, "rule": f"cadre:{c}"})

        # Profile phrases — gated (no unconditional avantages TRE)
        for phrase in _profile_intent_phrases(original_question, answers):
            if _normalize(phrase) == _normalize("avantages TRE"):
                if speech_act not in ("advantages",) or legal_object in _PERMISSION_LIKE_OBJETS:
                    provenance.append({"phrase": phrase, "rule": "gated_drop_avantages_tre"})
                    continue
            if _gate_phrase(
                phrase,
                speech_act=speech_act,
                legal_object=legal_object,
                low_confidence=low_confidence,
            ):
                raw_intentions.append(phrase)
                provenance.append({"phrase": phrase, "rule": "profile"})

    if low_confidence and not is_definition:
        # Conservative: keep mandatory_keywords only; drop optional cadre/profile phrases
        raw_intentions = []
        provenance.append({"phrase": "", "rule": "low_confidence_conservative"})
    else:
        pass

    # Safety: never inject procedural enrichment on definition asks
    if is_definition:
        raw_intentions = [
            p for p in raw_intentions if not _phrase_is_procedural_enrichment(p)
        ]

    seen: set = set()
    uniq: List[str] = []
    for phrase in list(mandatory) + raw_intentions:
        key = _normalize(phrase)
        if key and key not in seen:
            seen.add(key)
            uniq.append(phrase)

    if primary_query_override:
        primary_query = primary_query_override.strip()
    else:
        primary_query = (original_question or "").strip()

    enrich_parts = [primary_query]
    capped = uniq[:8]
    for phrase in capped:
        if _normalize(phrase) not in _normalize(primary_query):
            enrich_parts.append(phrase)
    derived = " ".join(p for p in enrich_parts if p).strip()

    primary_domain: LegalDomain = domains[0] if domains else "finance"
    forbid_modes = _build_forbid_modes(speech_act, legal_object, domains)
    multi_agent = _multi_agent_hint(
        speech_act, legal_object, domains, forbid_modes, cadre_key
    )
    if is_specialized_mono_extraction(extraction):
        multi_agent = False

    return RetrievalPlan(
        plan_id=str(uuid.uuid4()),
        expansion_policy_id=expansion_policy_id,
        plan_type=plan_type,
        original_question=original_question or "",
        primary_query=primary_query,
        speech_act=speech_act,
        speech_act_confidence=float(speech_act_confidence),
        legal_object=legal_object,
        legal_topics=legal_topics,
        cadre_key=cadre_key,
        conflict_resolved=conflict_resolved,
        domains=domains,
        primary_domain=primary_domain,
        mandatory_keywords=mandatory,
        optional_keywords=[],
        intention_phrases=capped,
        parallel_queries=[],
        multi_agent=multi_agent,
        forbid_modes=forbid_modes,
        derived_search_query=derived,
        force_exchange=primary_domain == "exchange" or cadre_key == "exchange",
        force_investment=primary_domain == "investment" or cadre_key == "investment",
        suppress_tre_dual_default=cadre_key
        in (
            "employment",
            "personal_fiscal",
            "business_fiscal",
            "fiscal",
            "student",
            "exchange",
            "investment",
            "company",
            "import",
        ),
        comparison_subjects=list(comparison_subjects or []),
        comparison_axes=list(comparison_axes or []),
        debug={
            "expansion_provenance": provenance,
            "cadre_resolution": cadre_debug,
        },
    )


def build_retrieval_plan_from_speech_result(
    original_question: str,
    speech: "SpeechActResult",
    *,
    knowledge_state: Optional["KnowledgeState"] = None,
    guidance_answers: Optional[Dict[str, str]] = None,
    **kwargs: Any,
) -> RetrievalPlan:
    return build_retrieval_plan(
        original_question=original_question,
        speech_act=speech.speech_act,
        speech_act_confidence=speech.speech_act_confidence,
        knowledge_state=knowledge_state,
        guidance_answers=guidance_answers,
        **kwargs,
    )
