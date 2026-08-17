"""Moteur d'entretien juridique — progression du raisonnement légal.

Distingue :
  PrimaryGoal   — objectif juridique de la question initiale (IMMUTABLE)
  CurrentBranch — branche explorée (ne change que si utile au Goal)

Une branche secondaire ne s'ouvre que si :
  - elle est explicitement demandée dans la question, OU
  - elle est nécessaire pour atteindre le PrimaryGoal

Si une branche n'apporte plus d'information utile au Goal → STOP.

Ne modifie jamais le pipeline RAG.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

from investment_engine.agents.legal_case import LegalCase

LEGAL_FACT_WEIGHTS: Dict[str, int] = {
    "investment": 100,
    "company_creation": 95,
    "regional_development_zone": 90,
    "equipment_purchase": 85,
    "export": 80,
    "industry_project": 75,
    "import_activity": 72,
    "startup": 70,
    "sme": 65,
    "tourism_project": 60,
    "agriculture": 55,
    "renewable_energy": 55,
    "study_project": 50,
    "value_added_growth": 40,
}

_SECONDARY_WEIGHT_THRESHOLD = 55

FACT_TO_QUESTION_FIELD: Dict[str, str] = {
    "investment": "has_investment",
    "company_creation": "has_company_creation",
    "regional_development_zone": "regional_development_zone",
    "export": "export_activity",
    "industry_project": "project_type",
    "startup": "project_type",
    "sme": "project_type",
    "tourism_project": "project_type",
    "agriculture": "project_type",
    "renewable_energy": "project_type",
    "equipment_purchase": "import_type_materiel",
    "import_activity": "import_projet",
    "study_project": "study_project",
    "value_added_growth": "study_project",
}

# ---------------------------------------------------------------------------
# PrimaryGoal / CurrentBranch
# ---------------------------------------------------------------------------

GOAL_TRE_ADVANTAGES = "tre_advantages"
GOAL_INVESTMENT = "investment"
GOAL_IMPORT = "import"
GOAL_EXPORT = "export"
GOAL_VAT = "vat"
GOAL_EXCHANGE = "exchange"
GOAL_COMPANY = "company_creation"
GOAL_TOURISM = "tourism"
GOAL_VAGUE = "vague"
GOAL_PERSONAL_FISCAL = "personal_fiscal"
GOAL_GENERIC = "generic"

BRANCH_TRE_GATE = "tre_gate"  # = sélection du contexte juridique (jamais un domaine supposé)
BRANCH_CONTEXT = "context_gate"
BRANCH_INVESTMENT = "investment"
BRANCH_IMPORT = "import"
BRANCH_EXPORT = "export"
BRANCH_VAT = "vat"
BRANCH_EXCHANGE = "exchange"
BRANCH_COMPANY = "company_creation"
BRANCH_TOURISM = "tourism"
BRANCH_EMPLOYMENT = "employment"
BRANCH_STUDENT = "student"
BRANCH_PERSONAL_FISCAL = "personal_fiscal"
BRANCH_ALL_ADVANTAGES = "all_advantages"
BRANCH_VAGUE = "vague"
BRANCH_NONE = "none"


@dataclass(frozen=True)
class PrimaryGoal:
    """Objectif juridique de la question initiale — ne change jamais."""

    kind: str
    label: str
    allowed_branches: Tuple[str, ...]
    # Questions d'entretien autorisées pour ce goal
    allowed_fields: Tuple[str, ...]


@dataclass(frozen=True)
class InterviewFrame:
    """Cadre d'entretien : Goal fixe + branche courante contrôlée."""

    primary_goal: PrimaryGoal
    current_branch: str

    def allows_field(self, field_id: str) -> bool:
        return field_id in self.primary_goal.allowed_fields

    def allows_branch(self, branch: str) -> bool:
        return branch in self.primary_goal.allowed_branches


_GOAL_CATALOG: Dict[str, PrimaryGoal] = {
    GOAL_TRE_ADVANTAGES: PrimaryGoal(
        kind=GOAL_TRE_ADVANTAGES,
        label="Identifier les avantages applicables au statut TRE",
        # Profil connu → d'abord le cadre juridique, puis l'arbre spécialisé choisi
        allowed_branches=(
            BRANCH_TRE_GATE,
            BRANCH_CONTEXT,
            BRANCH_INVESTMENT,
            BRANCH_COMPANY,
            BRANCH_IMPORT,
            BRANCH_EXCHANGE,
            BRANCH_EMPLOYMENT,
            BRANCH_STUDENT,
            BRANCH_PERSONAL_FISCAL,
            BRANCH_ALL_ADVANTAGES,
        ),
        allowed_fields=(
            "cadre_juridique",
            "cadre_juridique_choix",
            "project_type",
            "regional_development_zone",
            "export_activity",
            "has_company_creation",
            "import_investisseur",
            "import_projet",
            "import_type_materiel",
            "revenus_etrangers",
            "fiscalite_salarie",
            "nature_etudes",
            "paiement_devises",
            "transfert_objectif",
            "exchange_compte_devises",
            "exchange_rapatriement",
            "exchange_autorisation",
            "statut_residence_transfert",
            "transfert_nature",
            # Rétrocompatibilité réponses anciennes
            "has_investment",
            "situation_tre",
            "situation_economique",
        ),
    ),
    GOAL_INVESTMENT: PrimaryGoal(
        kind=GOAL_INVESTMENT,
        label="Identifier les avantages liés à un projet d'investissement",
        allowed_branches=(BRANCH_INVESTMENT,),
        allowed_fields=(
            "project_type",
            "regional_development_zone",
            "has_company_creation",
            "export_activity",
            "forme_juridique",
        ),
    ),
    GOAL_IMPORT: PrimaryGoal(
        kind=GOAL_IMPORT,
        label="Identifier les avantages liés à l'importation",
        allowed_branches=(BRANCH_IMPORT,),
        allowed_fields=(
            "import_investisseur",
            "import_projet",
            "import_type_materiel",
        ),
    ),
    GOAL_EXPORT: PrimaryGoal(
        kind=GOAL_EXPORT,
        label="Identifier les avantages liés à l'exportation",
        allowed_branches=(BRANCH_EXPORT,),
        allowed_fields=("export_entreprise", "export_totale", "project_type"),
    ),
    GOAL_VAT: PrimaryGoal(
        kind=GOAL_VAT,
        label="Identifier le régime d'exonération de TVA applicable",
        allowed_branches=(BRANCH_VAT,),
        allowed_fields=("tva_cadre", "tva_operation"),
    ),
    GOAL_EXCHANGE: PrimaryGoal(
        kind=GOAL_EXCHANGE,
        label="Qualifier une opération au regard du code des changes",
        allowed_branches=(BRANCH_EXCHANGE,),
        allowed_fields=(
            "transfert_objectif",
            "exchange_compte_devises",
            "exchange_rapatriement",
            "exchange_autorisation",
            "statut_residence_transfert",
            "transfert_nature",
        ),
    ),
    GOAL_COMPANY: PrimaryGoal(
        kind=GOAL_COMPANY,
        label="Identifier les avantages liés à la création d'entreprise",
        allowed_branches=(BRANCH_COMPANY, BRANCH_INVESTMENT),
        allowed_fields=(
            "project_type",
            "regional_development_zone",
            "export_activity",
        ),
    ),
    GOAL_TOURISM: PrimaryGoal(
        kind=GOAL_TOURISM,
        label="Identifier les avantages liés à un projet touristique",
        allowed_branches=(BRANCH_TOURISM, BRANCH_INVESTMENT),
        allowed_fields=(
            "regional_development_zone",
            "tourism_investisseur_origine",
            "tourism_financement",
            "project_type",
        ),
    ),
    GOAL_VAGUE: PrimaryGoal(
        kind=GOAL_VAGUE,
        label="Préciser le domaine juridique de la demande",
        allowed_branches=(BRANCH_VAGUE,),
        allowed_fields=("domaine_juridique", "profil_juridique", "objectif_juridique"),
    ),
    GOAL_PERSONAL_FISCAL: PrimaryGoal(
        kind=GOAL_PERSONAL_FISCAL,
        label="Identifier les avantages fiscaux personnels",
        allowed_branches=(BRANCH_NONE,),
        allowed_fields=(),
    ),
    GOAL_GENERIC: PrimaryGoal(
        kind=GOAL_GENERIC,
        label="Préciser la situation juridique",
        allowed_branches=(BRANCH_NONE,),
        allowed_fields=("situation_economique", "has_investment"),
    ),
}


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


def detect_primary_goal(raw_question: str) -> PrimaryGoal:
    """Déduit le PrimaryGoal UNIQUEMENT depuis la question initiale (immutable)."""
    qn = _normalize(raw_question)

    if re.search(r"\btva\b|exoneration\s+(?:de\s+)?tva", qn):
        return _GOAL_CATALOG[GOAL_VAT]

    if re.search(r"\bimporter\b|\bimport(?:ation|ateur)\b|import\s+de\b", qn):
        return _GOAL_CATALOG[GOAL_IMPORT]

    if re.search(r"\bexporter\b|exportatric|exportateur", qn):
        return _GOAL_CATALOG[GOAL_EXPORT]

    if re.search(
        r"transferer|transfert\s+(?:d['']?)?(?:argent|fonds|devises)|code\s+des\s+changes|"
        r"compte\s+(?:en\s+)?devises|ouvrir\s+un\s+compte|"
        r"je\s+(?:vais|souhaite|compte)\s+ouvrir\s+un\s+compte",
        qn,
    ):
        return _GOAL_CATALOG[GOAL_EXCHANGE]

    if re.search(r"hotel|projet\s+tourist|ouvrir\s+un\s+hotel", qn):
        return _GOAL_CATALOG[GOAL_TOURISM]

    # Projet économique explicite → prioritaire sur le seul statut TRE
    if re.search(
        r"creer?\s+(?:une\s+)?(?:societe|entreprise)|creation\s+d['']?(?:entreprise|societe)|"
        r"je\s+cree(?:r)?\s+(?:une\s+)?(?:societe|entreprise)|entreprise\s+industri",
        qn,
    ):
        return _GOAL_CATALOG[GOAL_COMPANY]

    if re.search(r"\binvestir\b|\binvestissement\b|projet\s+d['']?investissement", qn):
        return _GOAL_CATALOG[GOAL_INVESTMENT]

    has_tre = bool(
        re.search(
            r"\btre\b|tunisien(?:ne)?s?\s+resid(?:ant|ent).{0,20}etranger|"
            r"resid(?:ant|ent).{0,10}etranger",
            qn,
        )
    )
    if has_tre:
        return _GOAL_CATALOG[GOAL_TRE_ADVANTAGES]

    if re.search(
        r"\bmes\s+droits\b|avantages?\s+dont\s+je\s+peux|"
        r"^quels\s+sont\s+(?:mes\s+)?avantages\s*\??$|"
        r"que\s+prevoi[t\s]|^je\s+voudrais\s+savoir\b",
        qn,
    ):
        return _GOAL_CATALOG[GOAL_VAGUE]

    if re.search(r"avantage|fiscal", qn):
        return _GOAL_CATALOG[GOAL_GENERIC]

    return _GOAL_CATALOG[GOAL_GENERIC]


def _is_affirmative_investment_answer(raw: str) -> bool:
    rn = _normalize(raw or "")
    if not rn:
        return False
    if rn.startswith("non"):
        return False
    return rn.startswith("oui") or "investissement" in rn


def _is_negative_investment_answer(raw: str) -> bool:
    rn = _normalize(raw or "")
    return bool(rn) and (rn.startswith("non") or "personnel" in rn or "fiscal" in rn or "salari" in rn)


def _cadre_from_answers(answers: Dict[str, str]) -> str:
    """Réponse cadre (nouvelle) ou reconstruction depuis anciennes clés."""
    for key in ("cadre_juridique_choix", "cadre_juridique"):
        cadre = (answers.get(key) or "").strip()
        if cadre and cadre not in ("__answered__", "__pending__", "placeholder"):
            rn = _normalize(cadre)
            # « Tous les avantages » n'est pas un domaine : ignorer si un choix précis existe
            if key == "cadre_juridique" and "tous" in rn and "avantage" in rn:
                if not (answers.get("cadre_juridique_choix") or "").strip():
                    return cadre
                continue
            return cadre
    # Rétrocompatibilité : has_investment / situation_tre
    inv = answers.get("has_investment") or answers.get("situation_tre") or answers.get("situation_economique") or ""
    if not inv or inv in ("__answered__", "__pending__", "placeholder"):
        return ""
    rn = _normalize(inv)
    if _is_affirmative_investment_answer(inv) or "invest" in rn:
        return "Investissement en Tunisie"
    if "creation" in rn or "entreprise" in rn:
        return "Création d'entreprise"
    if "salari" in rn or "profession" in rn:
        return "Activité professionnelle (salarié)"
    if "etude" in rn or "etudiant" in rn:
        return "Études"
    if "personnel" in rn or "fiscal" in rn:
        return "Fiscalité personnelle"
    if "import" in rn or "douane" in rn:
        return "Importation / Douanes"
    if "change" in rn or "devise" in rn or "transfert" in rn:
        return "Opérations de change / transfert de devises"
    if rn.startswith("non"):
        return "Fiscalité personnelle"
    return ""


def resolve_branch_from_cadre(cadre_raw: str) -> str:
    """Mappe le cadre juridique choisi vers la branche spécialisée (arbre fermé)."""
    rn = _normalize(cadre_raw or "")
    if not rn:
        return BRANCH_TRE_GATE
    if "tous" in rn and "avantage" in rn:
        return BRANCH_ALL_ADVANTAGES
    # Code des changes avant importation (évite tout mélange d'arbres)
    if "change" in rn or "devise" in rn or "transfert" in rn:
        if re.search(r"\bimport|\bdouane", rn) and "change" not in rn and "devise" not in rn:
            return BRANCH_IMPORT
        return BRANCH_EXCHANGE
    if "invest" in rn:
        return BRANCH_INVESTMENT
    if "creation" in rn or ("entreprise" in rn and "salari" not in rn):
        return BRANCH_COMPANY
    if "salari" in rn or "profession" in rn:
        return BRANCH_EMPLOYMENT
    if "etude" in rn:
        return BRANCH_STUDENT
    if "fiscal" in rn or "personnel" in rn:
        return BRANCH_PERSONAL_FISCAL
    if "import" in rn or "douane" in rn:
        return BRANCH_IMPORT
    return BRANCH_TRE_GATE


def resolve_current_branch(
    goal: PrimaryGoal,
    answers: Optional[Dict[str, str]] = None,
) -> str:
    """Branche courante — ne change que si utile / explicitement ouverte pour le Goal."""
    answers = answers or {}

    if goal.kind == GOAL_TRE_ADVANTAGES:
        cadre = _cadre_from_answers(answers)
        if not cadre:
            # Profil connu, domaine juridique encore inconnu
            return BRANCH_TRE_GATE
        return resolve_branch_from_cadre(cadre)

    if goal.kind == GOAL_INVESTMENT:
        return BRANCH_INVESTMENT
    if goal.kind == GOAL_IMPORT:
        return BRANCH_IMPORT
    if goal.kind == GOAL_EXPORT:
        return BRANCH_EXPORT
    if goal.kind == GOAL_VAT:
        return BRANCH_VAT
    if goal.kind == GOAL_EXCHANGE:
        return BRANCH_EXCHANGE
    if goal.kind == GOAL_COMPANY:
        return BRANCH_COMPANY
    if goal.kind == GOAL_TOURISM:
        return BRANCH_TOURISM
    if goal.kind == GOAL_VAGUE:
        return BRANCH_VAGUE
    return BRANCH_NONE


def build_interview_frame(
    raw_question: str,
    answers: Optional[Dict[str, str]] = None,
) -> InterviewFrame:
    """Construit le cadre d'entretien (Goal fixe + branche courante)."""
    goal = detect_primary_goal(raw_question)
    branch = resolve_current_branch(goal, answers)
    # Garde-fou : jamais une branche hors Goal
    if branch not in goal.allowed_branches and goal.allowed_branches:
        branch = goal.allowed_branches[0]
    return InterviewFrame(primary_goal=goal, current_branch=branch)


def question_serves_primary_goal(field_id: str, frame: InterviewFrame) -> bool:
    """True si la question rapproche réellement du PrimaryGoal."""
    if not field_id:
        return False
    if not frame.allows_field(field_id):
        return False

    goal = frame.primary_goal
    branch = frame.current_branch

    # Gate TRE : uniquement le choix du contexte juridique
    if goal.kind == GOAL_TRE_ADVANTAGES and branch in (BRANCH_TRE_GATE, BRANCH_CONTEXT, BRANCH_ALL_ADVANTAGES):
        return field_id in ("cadre_juridique", "cadre_juridique_choix")

    if branch == BRANCH_INVESTMENT:
        return field_id in (
            "project_type",
            "regional_development_zone",
            "has_company_creation",
            "export_activity",
            "forme_juridique",
        )
    if branch == BRANCH_COMPANY:
        return field_id in ("project_type", "regional_development_zone", "export_activity")
    if branch == BRANCH_IMPORT:
        return field_id in (
            "import_type_materiel",
            "import_investisseur",
            "import_projet",
        )
    if branch == BRANCH_EXPORT:
        return field_id in ("export_entreprise", "export_totale", "project_type", "export_activity")
    if branch == BRANCH_VAT:
        return field_id.startswith("tva_")
    if branch == BRANCH_EXCHANGE:
        return field_id in (
            "transfert_objectif",
            "exchange_compte_devises",
            "exchange_rapatriement",
            "exchange_autorisation",
            "statut_residence_transfert",
            "transfert_nature",
        )
    if branch == BRANCH_EMPLOYMENT:
        return field_id in ("revenus_etrangers", "fiscalite_salarie")
    if branch == BRANCH_STUDENT:
        return field_id in ("nature_etudes", "paiement_devises")
    if branch == BRANCH_PERSONAL_FISCAL:
        return False
    if branch == BRANCH_TOURISM:
        return field_id in (
            "regional_development_zone",
            "tourism_investisseur_origine",
            "tourism_financement",
            "project_type",
        )
    if branch == BRANCH_VAGUE:
        return field_id in ("domaine_juridique", "profil_juridique", "objectif_juridique")

    return field_id in goal.allowed_fields


def goal_is_satisfied(
    frame: InterviewFrame,
    case: LegalCase,
    answered: Optional[Set[str]] = None,
    answers: Optional[Dict[str, str]] = None,
) -> bool:
    """True si le Goal est atteint → STOP / READY (pas de poursuite hors Goal)."""
    answered = answered or set()
    answers = answers or {}
    goal = frame.primary_goal
    branch = frame.current_branch

    if goal.kind == GOAL_TRE_ADVANTAGES:
        if branch in (BRANCH_TRE_GATE, BRANCH_CONTEXT):
            return False
        if branch == BRANCH_ALL_ADVANTAGES:
            # « Tous les avantages » → pas READY : il faut choisir un domaine
            return False
        if branch == BRANCH_PERSONAL_FISCAL:
            return True
        if branch == BRANCH_EMPLOYMENT:
            return "revenus_etrangers" in answered and "fiscalite_salarie" in answered
        if branch == BRANCH_STUDENT:
            return "nature_etudes" in answered and "paiement_devises" in answered
        if branch == BRANCH_INVESTMENT:
            if not _investment_branch_ready(case, answered):
                return False
            return "export_activity" in answered or case.has("export")
        if branch == BRANCH_COMPANY:
            if not _investment_branch_ready(case, answered):
                return False
            return "export_activity" in answered or case.has("export")
        if branch == BRANCH_IMPORT:
            type_ok = (
                "import_type_materiel" in answered
                or case.get_certainty("equipment_purchase") == "EXPLICIT"
            )
            inv_ok = "import_investisseur" in answered or bool(
                re.search(
                    r"\binvestisseur\b|en\s+tant\s+qu['']investisseur|"
                    r"je\s+suis\s+(?:un[e]?\s+)?investisseur",
                    _normalize(case.question or ""),
                )
            )
            projet_ok = (
                "import_projet" in answered
                or case.get_certainty("investment") == "EXPLICIT"
            )
            return type_ok and inv_ok and projet_ok
        if branch == BRANCH_EXCHANGE:
            qn = _normalize(case.question or "")
            compte_ok = "exchange_compte_devises" in answered or bool(
                re.search(r"compte\s+(?:en\s+)?devises|ouvrir\s+un\s+compte", qn)
            )
            objectif_ok = "transfert_objectif" in answered or compte_ok
            return (
                objectif_ok
                and compte_ok
                and "exchange_rapatriement" in answered
                and "exchange_autorisation" in answered
            )
        return False

    if goal.kind in (GOAL_INVESTMENT, GOAL_COMPANY):
        return _investment_branch_ready(case, answered)

    if goal.kind == GOAL_TOURISM:
        return case.has("regional_development_zone") or "regional_development_zone" in answered

    if goal.kind == GOAL_IMPORT:
        type_ok = (
            "import_type_materiel" in answered
            or case.get_certainty("equipment_purchase") == "EXPLICIT"
        )
        inv_ok = "import_investisseur" in answered or bool(
            re.search(
                r"\binvestisseur\b|en\s+tant\s+qu['']investisseur|"
                r"je\s+suis\s+(?:un[e]?\s+)?investisseur",
                _normalize(case.question or ""),
            )
        )
        projet_ok = (
            "import_projet" in answered
            or case.get_certainty("investment") == "EXPLICIT"
        )
        return type_ok and inv_ok and projet_ok

    if goal.kind == GOAL_EXPORT:
        return (
            "export_entreprise" in answered
            and "export_totale" in answered
            and (
                "project_type" in answered
                or any(case.has(k) for k in ("industry_project", "sme", "startup", "export"))
            )
        )

    if goal.kind == GOAL_VAT:
        return "tva_cadre" in answered and "tva_operation" in answered

    if goal.kind == GOAL_EXCHANGE:
        qn = _normalize(case.question or "")
        compte_ok = "exchange_compte_devises" in answered or bool(
            re.search(r"compte\s+(?:en\s+)?devises|ouvrir\s+un\s+compte", qn)
        )
        objectif_ok = "transfert_objectif" in answered or compte_ok
        return (
            objectif_ok
            and compte_ok
            and "exchange_rapatriement" in answered
            and "exchange_autorisation" in answered
        )

    if goal.kind == GOAL_VAGUE:
        return (
            "domaine_juridique" in answered
            and "profil_juridique" in answered
            and "objectif_juridique" in answered
        )

    if goal.kind == GOAL_PERSONAL_FISCAL:
        return True

    return False


def _investment_branch_ready(case: LegalCase, answered: Set[str]) -> bool:
    sector_keys = (
        "industry_project", "tourism_project", "agriculture",
        "renewable_energy", "export", "sme", "startup",
    )
    has_sector = any(case.has(k) for k in sector_keys) or "project_type" in answered
    if not case.has("investment") and not case.has("company_creation"):
        return False
    if not has_sector and not case.has("company_creation"):
        return False
    needs_zdr = (
        case.has("industry_project")
        or case.has("tourism_project")
        or case.has("company_creation")
    )
    if needs_zdr:
        return case.has("regional_development_zone") or "regional_development_zone" in answered
    return True


# ---------------------------------------------------------------------------
# Catalogue blocking_facts / scores
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AdvantageBlockingProfile:
    label: str
    blocking_facts: Tuple[str, ...]


CANONICAL_BLOCKING_PROFILES: Tuple[AdvantageBlockingProfile, ...] = (
    AdvantageBlockingProfile("Prime de développement régional", ("investment", "regional_development_zone")),
    AdvantageBlockingProfile("Prime PME", ("company_creation", "sme")),
    AdvantageBlockingProfile("Prime startup", ("company_creation", "startup")),
    AdvantageBlockingProfile(
        "Incitations financières et fiscales pour les projets touristiques",
        ("investment", "tourism_project"),
    ),
    AdvantageBlockingProfile("Prime export", ("investment", "export")),
    AdvantageBlockingProfile("Importation de biens d'équipement", ("investment", "equipment_purchase")),
    AdvantageBlockingProfile("Suspension de TVA sur équipements", ("investment", "equipment_purchase")),
    AdvantageBlockingProfile("Prime des études", ("study_project",)),
    AdvantageBlockingProfile("Prime augmentation de la valeur ajoutée", ("value_added_growth", "investment")),
    AdvantageBlockingProfile("Aide financière à l'investissement", ("investment",)),
    AdvantageBlockingProfile("Prime énergies renouvelables", ("investment", "renewable_energy")),
    AdvantageBlockingProfile("Prime agriculture", ("investment", "agriculture")),
)

CANONICAL_ADVANTAGE_REQUIREMENTS: List[Tuple[str, Tuple[str, ...]]] = [
    (p.label, p.blocking_facts) for p in CANONICAL_BLOCKING_PROFILES
]


@dataclass
class LegalProgressionScore:
    fact_key: str
    legal_weight: int
    advantages_blocked: int
    blocked_labels: List[str]

    @property
    def progression_rank(self) -> Tuple[int, int]:
        return (self.legal_weight, self.advantages_blocked)


def compute_blocking_fact_scores(case: LegalCase) -> Dict[str, LegalProgressionScore]:
    blocked_by: Dict[str, List[str]] = {}
    for profile in CANONICAL_BLOCKING_PROFILES:
        missing = [f for f in profile.blocking_facts if not case.has(f)]
        for fact in missing:
            blocked_by.setdefault(fact, []).append(profile.label)

    scores: Dict[str, LegalProgressionScore] = {}
    for fact, labels in blocked_by.items():
        scores[fact] = LegalProgressionScore(
            fact_key=fact,
            legal_weight=LEGAL_FACT_WEIGHTS.get(fact, 30),
            advantages_blocked=len(labels),
            blocked_labels=list(labels),
        )
    return scores


def which_missing_fact_maximizes_legal_progression(case: LegalCase) -> Optional[str]:
    scores = compute_blocking_fact_scores(case)
    if not scores:
        return None
    ranked = sorted(
        scores.values(),
        key=lambda s: (s.progression_rank, s.fact_key),
        reverse=True,
    )
    return ranked[0].fact_key


def dossier_allows_advantage_qualification(case: LegalCase) -> bool:
    if not case.has_economic_context() and not case.has("investment"):
        return False

    scores = compute_blocking_fact_scores(case)
    sector_keys = (
        "industry_project", "tourism_project", "agriculture",
        "renewable_energy", "export", "sme", "startup",
    )
    has_sector = any(case.has(k) for k in sector_keys)

    if case.has("investment"):
        if case.has("company_creation") and not has_sector:
            return case.has("regional_development_zone")
        if not has_sector:
            return False
        still_need_zdr = (
            (
                case.has("industry_project")
                or case.has("tourism_project")
                or case.has("company_creation")
            )
            and not case.has("regional_development_zone")
        )
        return not still_need_zdr

    primary_missing = [
        s for s in scores.values()
        if s.legal_weight >= _SECONDARY_WEIGHT_THRESHOLD
    ]
    return not primary_missing


def select_next_blocking_fact(
    case: LegalCase,
    *,
    answered_fields: Optional[set] = None,
    frame: Optional[InterviewFrame] = None,
) -> Optional[str]:
    answered = answered_fields or set()
    scores = compute_blocking_fact_scores(case)
    if not scores:
        return None

    if frame and goal_is_satisfied(frame, case, answered):
        return None

    if dossier_allows_advantage_qualification(case):
        return None

    sector_keys = (
        "industry_project", "tourism_project", "agriculture",
        "renewable_energy", "export", "sme", "startup",
    )
    has_sector = any(case.has(k) for k in sector_keys)

    # Sous Goal TRE : gate = cadre juridique (jamais présumer l'investissement)
    if frame and frame.primary_goal.kind == GOAL_TRE_ADVANTAGES:
        if frame.current_branch in (BRANCH_TRE_GATE, BRANCH_CONTEXT, BRANCH_ALL_ADVANTAGES):
            return None
        if frame.current_branch in (BRANCH_EMPLOYMENT, BRANCH_STUDENT, BRANCH_PERSONAL_FISCAL):
            return None
        if frame.current_branch == BRANCH_IMPORT:
            return None
        if frame.current_branch == BRANCH_EXCHANGE:
            return None

    if case.has("investment") and not has_sector:
        if "project_type" not in answered:
            for key in ("industry_project", "sme", "startup", "export", "tourism_project", "agriculture"):
                if key in scores:
                    return key
            return "industry_project"

    if (
        case.has("investment")
        and (case.has("company_creation") or has_sector)
        and not case.has("regional_development_zone")
        and "regional_development_zone" in scores
        and "regional_development_zone" not in answered
    ):
        return "regional_development_zone"

    ranked = sorted(
        scores.values(),
        key=lambda s: (s.progression_rank, s.fact_key),
        reverse=True,
    )

    for score in ranked:
        field = FACT_TO_QUESTION_FIELD.get(score.fact_key)
        if field and field in answered:
            continue
        if case.has(score.fact_key):
            continue
        if score.fact_key == "company_creation" and case.has("investment"):
            continue
        if score.legal_weight < _SECONDARY_WEIGHT_THRESHOLD and case.has("investment"):
            continue
        if frame and field and not question_serves_primary_goal(field, frame):
            continue
        return score.fact_key

    return None
