"""Compatibilité juridique stricte des chunks — profil ET domaine ET intentions.

Couche post-rerank : un chunk n'est conservé que si les trois critères sont réunis.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Set, Tuple

# ---------------------------------------------------------------------------
# Libellés cadre (messages utilisateur)
# ---------------------------------------------------------------------------

CADRE_LABELS: Dict[str, str] = {
    "personal_fiscal": "la fiscalité personnelle",
    "business_fiscal": "la fiscalité des entreprises",
    "fiscal": "la fiscalité personnelle",
    "employment": "l'activité professionnelle (salarié)",
    "student": "les études",
    "investment": "l'investissement",
    "company": "la création d'entreprise",
    "import": "l'importation / douanes",
    "exchange": "les opérations de change",
    "vat": "la TVA",
    "export": "l'export",
    "tourism": "le tourisme",
}

# Tags index: sector / non-personal cues used as packing exclusions.
# Alternative B: "vat" is a legal TOPIC and cadre key — it must NOT sit in the
# default forbid set (that caused cadre=vat to self-ban TVA-tagged chunks).
# Personal-like cadres explicitly re-include "vat" via
# _PERSONAL_LIKE_FORBIDDEN_PROFILE_TAGS.
_INVESTOR_PROFILE_TAGS: FrozenSet[str] = frozenset({
    "investment_law",
    "investment_prime",
    "regional_development",
    "apii",
    "foreign_investor",
    "exporter",
    "tourism",
    "industry",
    "pme",
    "startup",
    "customs",
})

# personal_fiscal / fiscal / employment / student: keep excluding topic tag "vat"
# so enterprise TVA chunks do not enter personal-style packing by tag alone.
_PERSONAL_LIKE_FORBIDDEN_PROFILE_TAGS: FrozenSet[str] = frozenset(
    set(_INVESTOR_PROFILE_TAGS) | {"vat"}
)

_CADRE_SUPPRESS_TRE_INVESTMENT_SEEDS: FrozenSet[str] = frozenset({
    "personal_fiscal",
    "business_fiscal",
    "fiscal",
    "employment",
    "student",
    "exchange",
    "import",
    "vat",
})


@dataclass(frozen=True)
class CadreLegalSpec:
    """Règles de compatibilité pour un cadre juridique guidage."""

    allowed_collection_domains: FrozenSet[str]
    forbidden_collection_domains: FrozenSet[str]
    allowed_text_patterns: Tuple[str, ...]
    forbidden_text_patterns: Tuple[str, ...]
    exchange_personal_patterns: Tuple[str, ...] = ()
    # Default excludes sector tags but NOT topic "vat" (VAT cadre must accept VAT).
    forbidden_profile_tags: FrozenSet[str] = _INVESTOR_PROFILE_TAGS


def _patterns(*parts: str) -> Tuple[str, ...]:
    return tuple(parts)


# Matrice de compatibilité par cadre
CADRE_SPECS: Dict[str, CadreLegalSpec] = {
    "personal_fiscal": CadreLegalSpec(
        allowed_collection_domains=frozenset({"finance"}),
        forbidden_collection_domains=frozenset({"investment"}),
        allowed_text_patterns=_patterns(
            r"\bfiscal|\bimp[oô]t|\birpp\b|\brevenu|\bexon[ée]ration|\babattement",
            r"\bconvention\s+fiscale|\bretenue|\bd[ée]claration|\bpatrimoine",
            r"\bfortune\b|\bcr[ée]dit\s+d['']imp[oô]t|\bnon[- ]r[ée]sid",
        ),
        forbidden_text_patterns=_patterns(
            r"investissement|\bprime.{0,25}(invest|d[ée]veloppement)|\bzdr\b",
            r"regime\s+preferentiel.{0,40}invest|projet.{0,25}invest",
            r"equipement|materiel|tva.{0,25}equipement",
            r"tourisme|hotellerie|projet\s+touristique",
            r"\bindustr|\bexportateur|creation.{0,20}entreprise|\bapii\b",
            r"rapatriement\s+des\s+fonds.{0,30}invest",
        ),
        exchange_personal_patterns=_patterns(
            r"obligation|declar|rapatriement|revenu|compte|devise|transfert",
        ),
        forbidden_profile_tags=_PERSONAL_LIKE_FORBIDDEN_PROFILE_TAGS,
    ),
    "employment": CadreLegalSpec(
        allowed_collection_domains=frozenset({"finance"}),
        forbidden_collection_domains=frozenset({"investment"}),
        allowed_text_patterns=_patterns(
            r"\bsalari|\brevenu|\bimp[oô]t|\bfiscal|\bretenue|\birpp\b",
            r"\bconvention\s+fiscale|\bexon[ée]ration|\babattement|\bnon[- ]r[ée]sid",
            r"source\s+[ée]trang",
        ),
        forbidden_text_patterns=_patterns(
            r"investissement|\bprime.{0,25}(invest|d[ée]veloppement)|\bzdr\b",
            r"importation|equipement|materiel|tva.{0,25}equipement",
            r"tourisme|hotellerie|\bindustr|\bexportateur|creation.{0,20}entreprise",
            r"regime\s+preferentiel.{0,40}invest",
        ),
        exchange_personal_patterns=_patterns(
            r"revenu|salaire|rapatriement|transfert|devise|obligation",
        ),
        forbidden_profile_tags=_PERSONAL_LIKE_FORBIDDEN_PROFILE_TAGS,
    ),
    "student": CadreLegalSpec(
        allowed_collection_domains=frozenset({"finance", "exchange"}),
        forbidden_collection_domains=frozenset({"investment"}),
        allowed_text_patterns=_patterns(
            r"\betudiant|\b[ée]tudes|\ballocation|\bexon[ée]ration|\bfiscal",
            r"transfert.{0,20}devise|paiement.{0,20}devise|\brevenu",
        ),
        forbidden_text_patterns=_patterns(
            r"investissement|\bprime.{0,25}invest|\bzdr\b|equipement|tourisme",
            r"regime\s+preferentiel.{0,40}invest|projet.{0,25}invest",
        ),
        exchange_personal_patterns=_patterns(
            r"etude|devise|transfert|allocation|paiement",
        ),
        forbidden_profile_tags=_PERSONAL_LIKE_FORBIDDEN_PROFILE_TAGS,
    ),
    "investment": CadreLegalSpec(
        allowed_collection_domains=frozenset({"investment", "finance"}),
        forbidden_collection_domains=frozenset(),
        allowed_text_patterns=_patterns(
            r"investissement|\bprime|\bzdr\b|developpement\s+regional",
            r"equipement|\btva\b|\bentreprise|\bindustr|\bexport",
        ),
        forbidden_text_patterns=_patterns(
            r"fiscalit[ée]\s+salar|\bsalaire.{0,30}etranger",
        ),
        forbidden_profile_tags=frozenset(),
    ),
    "company": CadreLegalSpec(
        allowed_collection_domains=frozenset({"company", "investment", "finance"}),
        forbidden_collection_domains=frozenset(),
        allowed_text_patterns=_patterns(
            r"creation.{0,20}entreprise|\bsoci[ée]t[ée]|\binvestissement|\bprime|\bpme\b|"
            r"constitution|immatriculation|registre\s+(?:du\s+|de\s+)?commerce|"
            r"\bSARL\b|\bSUARL\b|\bstatuts?\b|capital\s+social|g[ée]rance|"
            r"assembl[ée]e|liquidation|fusion",
        ),
        forbidden_text_patterns=_patterns(
            r"fiscalit[ée]\s+salar|\betudiant",
        ),
        forbidden_profile_tags=frozenset({"student"}),
    ),
    "import": CadreLegalSpec(
        allowed_collection_domains=frozenset({"exchange", "investment", "finance"}),
        forbidden_collection_domains=frozenset(),
        allowed_text_patterns=_patterns(
            r"import|douane|equipement|materiel|devise|change|franchise",
        ),
        forbidden_text_patterns=_patterns(
            r"fiscalit[ée]\s+salar|\bsalaire.{0,30}etranger|\birpp\b",
        ),
        forbidden_profile_tags=frozenset({"employee", "student"}),
    ),
    "exchange": CadreLegalSpec(
        allowed_collection_domains=frozenset({"exchange", "finance"}),
        forbidden_collection_domains=frozenset({"investment"}),
        allowed_text_patterns=_patterns(
            r"devise|change|transfert|compte|rapatriement|autorisation|cession",
        ),
        forbidden_text_patterns=_patterns(
            r"prime.{0,25}invest|\bzdr\b|tva.{0,25}equipement|tourisme|hotellerie",
            r"regime\s+preferentiel.{0,40}invest",
        ),
        forbidden_profile_tags=frozenset({
            "investment_prime", "regional_development", "tourism",
        }),
    ),
    "vat": CadreLegalSpec(
        allowed_collection_domains=frozenset({"finance"}),
        forbidden_collection_domains=frozenset({"investment"}),
        allowed_text_patterns=_patterns(
            r"\btva\b|taxe\s+sur\s+la\s+valeur|exon[ée]ration|suspension",
        ),
        forbidden_text_patterns=_patterns(
            r"investissement|\bprime.{0,25}invest|fiscalit[ée]\s+salar",
        ),
        # Explicit: VAT cadre must never forbid topic tag "vat".
        forbidden_profile_tags=_INVESTOR_PROFILE_TAGS,
    ),
    "export": CadreLegalSpec(
        allowed_collection_domains=frozenset({"investment", "finance"}),
        forbidden_collection_domains=frozenset(),
        allowed_text_patterns=_patterns(
            r"export|exportateur|totalement\s+export",
        ),
        forbidden_text_patterns=_patterns(
            r"fiscalit[ée]\s+salar|\betudiant",
        ),
        forbidden_profile_tags=_INVESTOR_PROFILE_TAGS,
    ),
    "tourism": CadreLegalSpec(
        allowed_collection_domains=frozenset({"investment", "finance"}),
        forbidden_collection_domains=frozenset(),
        allowed_text_patterns=_patterns(
            r"tourisme|hotellerie|projet\s+touristique",
        ),
        forbidden_text_patterns=_patterns(
            r"fiscalit[ée]\s+salar|\birpp\b",
        ),
        forbidden_profile_tags=_INVESTOR_PROFILE_TAGS,
    ),
}

# Cadre fiscal général (Lois de finances, TVA, impôts directs et indirects)
CADRE_SPECS["fiscal"] = CadreLegalSpec(
    allowed_collection_domains=frozenset({"finance"}),
    forbidden_collection_domains=frozenset({"investment"}),
    allowed_text_patterns=_patterns(
        r"\bfiscal|\bimp[oô]t|\btva\b|\birpp\b|\bis\b|\brevenu|\bexon[ée]ration|\babattement",
        r"\btaux\b|\bbar[èe]me|\btranche|\bd[ée]claration|\bdroit\s+de\s+douane|\bsuspension",
    ),
    forbidden_text_patterns=_patterns(
        r"tourisme|hotellerie|projet\s+touristique",
    ),
    exchange_personal_patterns=CADRE_SPECS["personal_fiscal"].exchange_personal_patterns,
    forbidden_profile_tags=_INVESTOR_PROFILE_TAGS,
)

# Fiscalité des entreprises / PME — finance LF, sans filtre « personne physique »
CADRE_SPECS["business_fiscal"] = CadreLegalSpec(
    allowed_collection_domains=frozenset({"finance", "company"}),
    forbidden_collection_domains=frozenset(),
    allowed_text_patterns=_patterns(
        r"\bfiscal|\bimp[oô]t|\bis\b|\bsoci[eé]t[eé]|\bpme\b|\bstartup\b",
        r"\bexon[ée]ration|\br[ée]gime\s+fiscal|\bavantages?\s+fiscaux?",
        r"cr[ée]ation\s+d['']entreprise|\bcodes?\s+des?\s+soci[eé]t[eé]s",
    ),
    forbidden_text_patterns=_patterns(
        r"fiscalit[ée]\s+salar|\birpp\b|\brevenu\s+salarial",
    ),
    forbidden_profile_tags=frozenset(),
)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


def infer_chunk_collection_domain(chunk: Dict[str, Any]) -> str:
    """Domaine collection : finance | investment | exchange | company | other."""
    coll = str(chunk.get("collection") or chunk.get("_collection") or "").lower()
    explicit = str(chunk.get("legal_domain") or chunk.get("domain") or "").lower()
    if explicit in ("finance", "investment", "exchange", "changes", "company"):
        return "exchange" if explicit == "changes" else explicit
    if "exchange" in coll or "change" in coll:
        return "exchange"
    if coll == "company_code" or "company" in coll:
        return "company"
    if "investment" in coll or "invest" in coll:
        return "investment"
    if "finance" in coll or "fiscal" in coll or "loi_finance" in coll or coll.startswith("lf") or "impot" in coll or "tva" in coll:
        return "finance"
    return explicit or coll or "other"


def detect_user_profile_flags(
    question: str = "",
    guidance_answers: Optional[Dict[str, str]] = None,
) -> Set[str]:
    """Profils détectés (tre, employee, student, …)."""
    flags: Set[str] = set()
    joined = _normalize(
        f"{question} {' '.join(str(v) for v in dict(guidance_answers or {}).values())}"
    )
    if re.search(r"\btre\b|residant.{0,20}etranger|tunisien.{0,15}non.?resid", joined):
        flags.add("tre")
    if "salari" in joined or "profession" in joined:
        flags.add("employee")
    if "etude" in joined:
        flags.add("student")
    return flags


def _chunk_text_blob(chunk: Dict[str, Any]) -> str:
    return " ".join(
        str(chunk.get(k) or "")
        for k in ("chunk_text", "full_article_text", "title", "theme", "search_text")
    )


def _matches_any(text: str, patterns: Sequence[str]) -> bool:
    norm = _normalize(text)
    for pat in patterns:
        if re.search(pat, norm, re.IGNORECASE):
            return True
    return False


def _intention_hits(text: str, intentions: Sequence[str]) -> int:
    norm_text = _normalize(text)
    hits = 0
    for phrase in intentions:
        tokens = [t for t in _normalize(phrase).split() if len(t) > 3]
        if tokens and all(tok in norm_text for tok in tokens[:2]):
            hits += 1
    return hits


@dataclass
class ChunkCompatEvaluation:
    """Résultat d'évaluation — KEEP uniquement si les trois critères sont vrais."""

    profile_ok: bool
    domain_ok: bool
    intentions_ok: bool
    decision: str
    reason: str
    collection: str = ""
    chunk_domain: str = ""

    @property
    def keep(self) -> bool:
        return self.profile_ok and self.domain_ok and self.intentions_ok

    def to_debug_dict(self, label: str = "", score: Any = None) -> Dict[str, Any]:
        return {
            "label": label,
            "score": score,
            "collection": self.collection,
            "domain": self.chunk_domain,
            "profile_ok": self.profile_ok,
            "domain_ok": self.domain_ok,
            "intentions_ok": self.intentions_ok,
            "decision": self.decision,
            "reason": self.reason,
        }


def evaluate_chunk_legal_compatibility(
    chunk: Dict[str, Any],
    *,
    cadre_key: str,
    intentions: Sequence[str],
    question: str = "",
    guidance_answers: Optional[Dict[str, str]] = None,
    min_score: float = 0.0,
    allowed_domains: Optional[Sequence[str]] = None,
) -> ChunkCompatEvaluation:
    """Évalue profil + domaine + intentions (logique ET stricte)."""
    score = float(chunk.get("rerank_score") or 0.0)
    collection = str(chunk.get("collection") or chunk.get("_collection") or "?")
    chunk_domain = infer_chunk_collection_domain(chunk)
    text = _chunk_text_blob(chunk)
    tags = {str(t).lower() for t in (chunk.get("tags") or [])}

    if score < min_score:
        return ChunkCompatEvaluation(
            profile_ok=False,
            domain_ok=False,
            intentions_ok=False,
            decision="DROP",
            reason="score insuffisant",
            collection=collection,
            chunk_domain=chunk_domain,
        )

    effective_cadre = "business_fiscal" if cadre_key == "finance" else cadre_key
    spec = CADRE_SPECS.get(effective_cadre)
    effective_allowed_domains: Set[str] = set()
    if allowed_domains:
        effective_allowed_domains = {str(d).lower() for d in allowed_domains}
    elif spec:
        effective_allowed_domains = set(spec.allowed_collection_domains)

    if not spec or cadre_key in ("unknown", "all"):
        if not effective_allowed_domains or chunk_domain in effective_allowed_domains:
            return ChunkCompatEvaluation(
                profile_ok=True,
                domain_ok=True,
                intentions_ok=True,
                decision="KEEP",
                reason="allowed multi-domain" if allowed_domains else "",
                collection=collection,
                chunk_domain=chunk_domain,
            )

    chunk_spec = CADRE_SPECS.get(chunk_domain) or spec
    profile_flags = detect_user_profile_flags(question, guidance_answers)

    # --- Profil compatible ---
    profile_ok = True
    profile_reason = ""
    if chunk_spec and tags & chunk_spec.forbidden_profile_tags:
        profile_ok = False
        profile_reason = "profil incompatible (tags hors cadre)"
    if profile_ok and profile_flags & {"tre", "employee", "student"}:
        if chunk_spec and _matches_any(text, chunk_spec.forbidden_text_patterns):
            profile_ok = False
            profile_reason = "profil incompatible (TRE/salarié détourné vers un autre domaine)"
        elif "tre" in profile_flags and chunk_domain == "investment" and re.search(
            r"tre.{0,50}invest|invest.{0,50}tre|regime\s+preferentiel",
            _normalize(text),
        ):
            profile_ok = False
            profile_reason = "profil incompatible (mention TRE en contexte investissement)"

    # --- Domaine compatible ---
    domain_ok = True
    domain_reason = ""
    if effective_allowed_domains and chunk_domain in effective_allowed_domains:
        domain_ok = True
        domain_reason = "allowed multi-domain"
    elif spec and chunk_domain in spec.forbidden_collection_domains:
        domain_ok = False
        domain_reason = "domaine incompatible (collection interdite)"
    elif spec and _matches_any(text, spec.forbidden_text_patterns):
        domain_ok = False
        domain_reason = "domaine incompatible (thème interdit)"
    elif chunk_domain == "exchange":
        if spec and "exchange" not in spec.allowed_collection_domains:
            if spec.exchange_personal_patterns and _matches_any(text, spec.exchange_personal_patterns):
                domain_ok = True
                domain_reason = "allowed exchange personal"
            else:
                domain_ok = False
                domain_reason = "domaine incompatible (change hors obligations personnelles)"
        elif spec and _matches_any(text, spec.forbidden_text_patterns):
            domain_ok = False
            domain_reason = "domaine incompatible (thème interdit)"
    elif spec and chunk_domain not in spec.allowed_collection_domains:
        domain_ok = False
        domain_reason = "domaine incompatible (collection hors cadre)"
    elif spec and _matches_any(text, spec.forbidden_text_patterns):
        domain_ok = False
        domain_reason = "domaine incompatible (thème interdit)"
    else:
        domain_ok = False
        domain_reason = "domain not planned"

    # --- Intentions compatibles ---
    intentions_ok = True
    intention_reason = ""
    allowed_match = _matches_any(text, chunk_spec.allowed_text_patterns) if chunk_spec else False
    intention_hits = _intention_hits(text, intentions)
    if chunk_spec and _matches_any(text, chunk_spec.forbidden_text_patterns):
        intentions_ok = False
        intention_reason = "intentions incompatibles (thème interdit)"
    elif effective_allowed_domains and chunk_domain in effective_allowed_domains:
        intentions_ok = True
    elif not allowed_match and intention_hits < 1:
        intentions_ok = False
        intention_reason = "intentions incompatibles (aucun thème autorisé)"
    elif chunk_domain == "finance" and not allowed_match:
        intentions_ok = False
        intention_reason = "intentions incompatibles (texte fiscal hors cadre)"

    keep = profile_ok and domain_ok and intentions_ok
    if keep:
        reason = domain_reason if domain_reason == "allowed multi-domain" else ""
    elif not profile_ok:
        reason = profile_reason
    elif not domain_ok:
        reason = domain_reason
    else:
        reason = intention_reason

    return ChunkCompatEvaluation(
        profile_ok=profile_ok,
        domain_ok=domain_ok,
        intentions_ok=intentions_ok,
        decision="KEEP" if keep else "DROP",
        reason=reason,
        collection=collection,
        chunk_domain=chunk_domain,
    )


def filter_chunks_strict(
    chunks: Sequence[Dict[str, Any]],
    *,
    cadre_key: str,
    intentions: Sequence[str],
    question: str = "",
    guidance_answers: Optional[Dict[str, str]] = None,
    min_score: float = 0.0,
    allowed_domains: Optional[Sequence[str]] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Filtre strict — retourne (retenus, évaluations debug)."""
    retained: List[Dict[str, Any]] = []
    evaluations: List[Dict[str, Any]] = []
    for chunk in chunks:
        ev = evaluate_chunk_legal_compatibility(
            chunk,
            cadre_key=cadre_key,
            intentions=intentions,
            question=question,
            guidance_answers=guidance_answers,
            min_score=min_score,
            allowed_domains=allowed_domains,
        )
        label = str(chunk.get("article_label") or chunk.get("article") or "?")
        evaluations.append(ev.to_debug_dict(label=label, score=chunk.get("rerank_score")))
        if ev.keep:
            retained.append(chunk)
    return retained, evaluations


def evaluate_chunk_legal_compatibility_relaxed(
    chunk: Dict[str, Any],
    *,
    cadre_key: str,
    question: str = "",
    guidance_answers: Optional[Dict[str, str]] = None,
    min_score: float = 0.0,
    allowed_domains: Optional[Sequence[str]] = None,
) -> ChunkCompatEvaluation:
    """Relaxed cadre gate: score + domain (+ soft profile), intentions not required."""
    score = float(chunk.get("rerank_score") or 0.0)
    collection = str(chunk.get("collection") or chunk.get("_collection") or "?")
    chunk_domain = infer_chunk_collection_domain(chunk)
    text = _chunk_text_blob(chunk)

    if score < min_score:
        return ChunkCompatEvaluation(
            profile_ok=False,
            domain_ok=False,
            intentions_ok=True,
            decision="DROP",
            reason="score insuffisant",
            collection=collection,
            chunk_domain=chunk_domain,
        )

    effective_cadre = "business_fiscal" if cadre_key == "finance" else cadre_key
    spec = CADRE_SPECS.get(effective_cadre)
    effective_allowed_domains: Set[str] = set()
    if allowed_domains:
        effective_allowed_domains = {str(d).lower() for d in allowed_domains}
    elif spec:
        effective_allowed_domains = set(spec.allowed_collection_domains)

    if not spec or cadre_key in ("unknown", "all"):
        if not effective_allowed_domains or chunk_domain in effective_allowed_domains:
            return ChunkCompatEvaluation(
                profile_ok=True,
                domain_ok=True,
                intentions_ok=True,
                decision="KEEP",
                reason="allowed multi-domain" if allowed_domains else "relaxed: no cadre spec",
                collection=collection,
                chunk_domain=chunk_domain,
            )

    chunk_spec = CADRE_SPECS.get(chunk_domain) or spec
    profile_ok = True
    profile_reason = ""
    profile_flags = detect_user_profile_flags(question, guidance_answers)
    if profile_flags & {"tre", "employee", "student"}:
        if chunk_spec and _matches_any(text, chunk_spec.forbidden_text_patterns):
            profile_ok = False
            profile_reason = "profil incompatible (TRE/salarié détourné)"

    domain_ok = True
    domain_reason = ""
    if effective_allowed_domains and chunk_domain in effective_allowed_domains:
        domain_ok = True
        domain_reason = "allowed multi-domain"
    elif spec and chunk_domain in spec.forbidden_collection_domains:
        domain_ok = False
        domain_reason = "domaine incompatible (collection interdite)"
        domain_ok = True
        domain_reason = "allowed multi-domain"
    elif chunk_domain not in spec.allowed_collection_domains:
        if chunk_domain == "exchange" and spec.exchange_personal_patterns:
            domain_ok = bool(_matches_any(text, spec.exchange_personal_patterns))
            if not domain_ok:
                domain_reason = "domaine incompatible (change hors cadre)"
        else:
            domain_ok = False
            domain_reason = "domaine incompatible (collection hors cadre)"
    elif spec and _matches_any(text, spec.forbidden_text_patterns):
        domain_ok = False
        domain_reason = "domaine incompatible (thème interdit)"

    keep = profile_ok and domain_ok
    reason = "" if keep else (profile_reason or domain_reason)
    return ChunkCompatEvaluation(
        profile_ok=profile_ok,
        domain_ok=domain_ok,
        intentions_ok=True,
        decision="KEEP" if keep else "DROP",
        reason=reason or ("allowed multi-domain" if keep and effective_allowed_domains else "relaxed keep"),
        collection=collection,
        chunk_domain=chunk_domain,
    )


def filter_chunks_relaxed(
    chunks: Sequence[Dict[str, Any]],
    *,
    cadre_key: str,
    question: str = "",
    guidance_answers: Optional[Dict[str, str]] = None,
    min_score: float = 0.0,
    allowed_domains: Optional[Sequence[str]] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Relaxed filter — domain-oriented; skips intention / forbidden-profile-tag gates."""
    retained: List[Dict[str, Any]] = []
    evaluations: List[Dict[str, Any]] = []
    for chunk in chunks:
        ev = evaluate_chunk_legal_compatibility_relaxed(
            chunk,
            cadre_key=cadre_key,
            question=question,
            guidance_answers=guidance_answers,
            min_score=min_score,
            allowed_domains=allowed_domains,
        )
        label = str(chunk.get("article_label") or chunk.get("article") or "?")
        debug = ev.to_debug_dict(label=label, score=chunk.get("rerank_score"))
        debug["mode"] = "relaxed"
        evaluations.append(debug)
        if ev.keep:
            retained.append(chunk)
    return retained, evaluations
    return retained, evaluations


def should_apply_strict_cadre_filter(cadre_key: str) -> bool:
    effective = "business_fiscal" if cadre_key == "finance" else cadre_key
    return effective not in ("unknown", "all") and (effective in CADRE_SPECS or cadre_key in CADRE_SPECS)


def should_suppress_tre_investment_seeds(
    guidance_answers: Optional[Dict[str, str]] = None,
) -> bool:
    """True si l'enrichissement TRE→investissement ne doit pas s'appliquer."""
    from investment_engine.retrieval_strategy import resolve_cadre_key

    cadre = resolve_cadre_key(guidance_answers)
    return cadre in _CADRE_SUPPRESS_TRE_INVESTMENT_SEEDS


def build_cadre_mismatch_hint(cadre_key: str) -> str:
    label = CADRE_LABELS.get(cadre_key, "le domaine juridique sélectionné")
    return (
        f"Les textes consultés ne contiennent pas de disposition spécifique relative "
        f"aux avantages liés à {label}.\n\n"
        f"Les documents retrouvés concernent principalement les investissements ou "
        f"les opérations de change, qui ne correspondent pas au domaine juridique sélectionné."
    )
