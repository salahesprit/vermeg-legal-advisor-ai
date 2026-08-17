"""Legal User Profiling v2 — entretien juridique progressif.

Hiérarchie :
  Niveau 1 — Profil utilisateur  (qui êtes-vous ?)
  Niveau 2 — Situation juridique  (résident / TRE / non-résident ?)
  Niveau 3 — Objet de la demande  (que voulez-vous savoir ?)
  Niveau 4 — Contexte            (secteur / localisation — Entrepreneur/Investisseur seulement)

La couche intervient AVANT la fusion finale (harmonize_knowledge) sans toucher au retrieval.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Dict, List, Optional

from investment_engine.agents.base import LegalProfile, ProfileQuestion

# ---------------------------------------------------------------------------
# Normalisation interne
# ---------------------------------------------------------------------------

def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


# ---------------------------------------------------------------------------
# Détection : question suffisamment précise (aucun profilage nécessaire)
# ---------------------------------------------------------------------------

_SUFFICIENT_EXPORT_ZDR_RE = re.compile(
    r"totalement\s+exportatric|entreprise\s+exportatric|"
    r"zone\s+de\s+developpement\s+regional|\bzdr\b|"
    r"cumul|cumuler",
    re.I,
)

_SUFFICIENT_SPECIFIC_PROJECT_RE = re.compile(
    r"prime\s+de\s+developpement\s+regional|"
    r"loi\s+n[°o]?\s*2016|decret\s+n[°o]?\s*2017|"
    r"art\.?\s*\d+|loi\s+de\s+finances\s+20\d{2}",
    re.I,
)

_INVESTMENT_TYPE_RE = re.compile(
    r"societe|entreprise|extension|exportatric|startup|\bppp\b|partenariat",
    re.I,
)

_SECTOR_RE = re.compile(
    r"agricol|industr|service|tourisme|energie|renouvelable|"
    r"\btic\b|technolog|informatique|agroindustr",
    re.I,
)

_LOCATION_RE = re.compile(
    r"zone\s+de\s+developpement\s+regional|\bzdr\b|hors\s+zdr|"
    r"implant(?:e|ation)|localisation",
    re.I,
)

_OBJECTIF_EXPLICIT_RE = re.compile(
    r"investir|creer\s+(?:une\s+)?(?:societe|entreprise)|"
    r"transfert|devise|compte\s+bancaire",
    re.I,
)

_PERSON_TYPE_RE = re.compile(
    r"personne\s+physique|personne\s+morale|entreprise|"
    r"\btre\b|non[- ]?resident|resident\s+(?:en\s+)?tunisie",
    re.I,
)

_EXONERATION_RE = re.compile(r"exon[ée]ration", re.I)

_SPECIFIC_TAX_RE = re.compile(
    r"\btva\b|impot\s+sur\s+(?:les\s+)?societes|\bis\b|"
    r"impot\s+sur\s+(?:le\s+)?revenu|\bir\b|"
    r"droits?\s+de\s+consommation|\bddc\b|"
    r"contribution\s+sociale|\bfoprolos\b",
    re.I,
)

_SPECIFIC_BENEFICIARY_RE = re.compile(
    r"exportateur|startup|pme|\bppp\b|zone\s+franche|zdr|"
    r"personne\s+physique|personne\s+morale",
    re.I,
)

_FISCAL_ADVANTAGES_RE = re.compile(
    r"avantages?\s+fiscaux?|fiscalit[ée]|mesures?\s+fiscales?",
    re.I,
)

_INVESTMENT_VAGUE_RE = re.compile(
    r"\binvestir\b|\binvestissement\b|\bprojet\s+d['']investissement\b",
    re.I,
)

# Détection TRE dans la question initiale (permet de court-circuiter le niveau 2)
_TRE_RE = re.compile(
    r"\btre\b|tunisien(?:ne)?s?\s+resid(?:ent|ant|e)?(?:s)?\s+(?:a|à)\s+l\s*['']?\s*etranger|"
    r"tunsien(?:ne)?s?\s+resid(?:ent|ant|e)?(?:s)?\s+(?:a|à)\s+l\s*['']?\s*etranger|"
    r"resid(?:ent|ant|e)?(?:s)?\s+(?:a|à)\s+l\s*['']?\s*etranger|"
    r"diaspora|expatrie",
    re.I,
)

# Détection société / entreprise déjà mentionnée dans la question
_SOCIETE_RE = re.compile(
    r"\bsociete\b|\bentreprise\b|\bsa\b|\bsarl\b|\bsucc(?:ursale)?\b",
    re.I,
)


def is_question_sufficiently_precise(question: str) -> bool:
    """True si la question est déjà assez contextualisée — aucun profilage nécessaire."""
    n = _normalize(question or "")
    if len(n.split()) >= 28 and _SECTOR_RE.search(n) and _LOCATION_RE.search(n):
        return True
    if _SUFFICIENT_EXPORT_ZDR_RE.search(n) and (
        _SUFFICIENT_SPECIFIC_PROJECT_RE.search(n) or "export" in n
    ):
        return True
    if _SUFFICIENT_SPECIFIC_PROJECT_RE.search(n) and _INVESTMENT_TYPE_RE.search(n):
        return True
    if _OBJECTIF_EXPLICIT_RE.search(n) and _SECTOR_RE.search(n) and _LOCATION_RE.search(n):
        return True
    if _EXONERATION_RE.search(n) and _SPECIFIC_TAX_RE.search(n) and (
        _SPECIFIC_BENEFICIARY_RE.search(n) or _SECTOR_RE.search(n) or _LOCATION_RE.search(n)
    ):
        return True
    if _EXONERATION_RE.search(n) and _PERSON_TYPE_RE.search(n) and _SECTOR_RE.search(n):
        return True
    return False


# ---------------------------------------------------------------------------
# Banque de questions v2
# ---------------------------------------------------------------------------

_QUESTION_BANK: Dict[str, ProfileQuestion] = {
    # Niveau 1 — Profil utilisateur
    "profil_utilisateur": ProfileQuestion(
        id="profil_utilisateur",
        prompt="Afin de vous orienter vers les textes juridiques les plus adaptés, pouvez-vous préciser votre situation ?",
        options=[
            "Particulier",
            "Salarié",
            "Entrepreneur / Investisseur",
            "Société",
            "Étudiant",
            "Retraité",
            "Autre",
        ],
        priority=1,
    ),
    # Niveau 2 — Situation juridique (selon profil_utilisateur)
    "situation_juridique_particulier": ProfileQuestion(
        id="situation_juridique_particulier",
        prompt="Vous êtes :",
        options=[
            "Résident en Tunisie",
            "Tunisien Résidant à l'Étranger (TRE)",
            "Non-résident",
        ],
        priority=2,
    ),
    "situation_juridique_salarie": ProfileQuestion(
        id="situation_juridique_salarie",
        prompt="Vous êtes :",
        options=[
            "Résident en Tunisie",
            "Tunisien Résidant à l'Étranger (TRE)",
            "Non-résident",
        ],
        priority=2,
    ),
    "situation_juridique_retraite": ProfileQuestion(
        id="situation_juridique_retraite",
        prompt="Vous êtes :",
        options=[
            "Résident en Tunisie",
            "Tunisien Résidant à l'Étranger (TRE)",
            "Non-résident",
        ],
        priority=2,
    ),
    "situation_juridique_etudiant": ProfileQuestion(
        id="situation_juridique_etudiant",
        prompt="Vous êtes :",
        options=[
            "Résident en Tunisie",
            "Tunisien Résidant à l'Étranger (TRE)",
            "Non-résident",
        ],
        priority=2,
    ),
    "situation_juridique_societe": ProfileQuestion(
        id="situation_juridique_societe",
        prompt="Votre société est :",
        options=[
            "Tunisienne",
            "Étrangère",
            "Totalement exportatrice",
            "Partiellement exportatrice",
        ],
        priority=2,
    ),
    # Niveau 3 — Objet de la demande
    "objet_demande": ProfileQuestion(
        id="objet_demande",
        prompt="Que souhaitez-vous connaître ?",
        options=[
            "Avantages fiscaux",
            "Primes d'investissement",
            "TVA",
            "Douanes",
            "Code des changes",
            "Fiscalité des revenus",
            "Autre",
        ],
        priority=3,
    ),
    # Niveau 4 — Contexte (Entrepreneur/Investisseur seulement)
    "secteur": ProfileQuestion(
        id="secteur",
        prompt="Secteur d'activité :",
        options=[
            "Industrie",
            "Agriculture",
            "TIC",
            "Tourisme",
            "Services",
            "Énergie",
            "Autre",
        ],
        priority=4,
    ),
    "localisation": ProfileQuestion(
        id="localisation",
        prompt="Localisation du projet ?",
        options=[
            "Zone de développement régional",
            "Hors ZDR",
            "Je ne sais pas",
        ],
        priority=5,
    ),
    # Questions conservées pour compatibilité interne (arbre investment / exoneration)
    "type_investissement": ProfileQuestion(
        id="type_investissement",
        prompt="Quel type d'investissement ?",
        options=[
            "Société",
            "Extension",
            "Projet exportateur",
            "Startup",
            "PPP",
        ],
        priority=4,
    ),
    "activite": ProfileQuestion(
        id="activite",
        prompt="Activité principale ?",
        options=[
            "Industrie",
            "Agriculture",
            "Services",
            "Énergie",
        ],
        priority=5,
    ),
    "forme_juridique": ProfileQuestion(
        id="forme_juridique",
        prompt="Forme juridique envisagée ?",
        options=[
            "Société",
            "Succursale",
            "Personne physique",
            "Autre",
        ],
        priority=6,
    ),
    "type_personne": ProfileQuestion(
        id="type_personne",
        prompt="Vous êtes :",
        options=[
            "Personne physique",
            "Société",
        ],
        priority=1,
    ),
    "statut_resident": ProfileQuestion(
        id="statut_resident",
        prompt="Statut de résidence ?",
        options=[
            "Résident",
            "TRE",
            "Non résident",
        ],
        priority=2,
    ),
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _answered(answers: Dict[str, str], field: str) -> bool:
    v = (answers.get(field) or "").strip()
    return bool(v) and v != "__pending__"


def _norm_answer(answers: Dict[str, str], field: str) -> str:
    return _normalize(answers.get(field, ""))


# ---------------------------------------------------------------------------
# Arbre de décision v2 (hiérarchique 4 niveaux)
# ---------------------------------------------------------------------------

def _is_entrepreneur(val: str) -> bool:
    n = _normalize(val)
    return any(k in n for k in ("entrepreneur", "investisseur", "investir"))


def _is_societe(val: str) -> bool:
    n = _normalize(val)
    return "societ" in n and "entrepreneur" not in n


def _is_tre_answer(val: str) -> bool:
    n = _normalize(val)
    return "tre" in n or "etranger" in n or "diaspora" in n or "expatrie" in n


def _situation_q_for_profil(profil_val: str) -> Optional[str]:
    """Question niveau 2 selon le profil utilisateur."""
    n = _normalize(profil_val)
    if "societ" in n:
        return "situation_juridique_societe"
    if "salari" in n:
        return "situation_juridique_salarie"
    if "retraite" in n or "retraité" in n:
        return "situation_juridique_retraite"
    if "etudiant" in n or "étudiant" in n:
        return "situation_juridique_etudiant"
    # Particulier, Autre, Entrepreneur -> question résidence
    return "situation_juridique_particulier"


def _situation_already_known_from_question(question_n: str) -> Optional[str]:
    """Retourne le statut de résidence si la question le mentionne déjà explicitement."""
    if _TRE_RE.search(question_n):
        return "Tunisien Résidant à l'Étranger (TRE)"
    if re.search(r"non[- ]?resident", question_n, re.I):
        return "Non-résident"
    if re.search(r"resident\s+en\s+tunisie|resident\s+tunisie", question_n, re.I):
        return "Résident en Tunisie"
    return None


def _next_field_hierarchical(answers: Dict[str, str], question: str) -> Optional[str]:
    """Détermine le prochain champ à demander selon l'arbre hiérarchique v2.

    Exception : si le statut de résidence est déjà présent dans la question initiale
    (ex: 'tunisien résident à l'étranger'), on ne pose PAS le niveau 2 — il est
    pré-rempli implicitement.
    """
    n_question = _normalize(question)
    situation_from_question = _situation_already_known_from_question(n_question)

    # Niveau 1 — Profil utilisateur (toujours demandé en premier)
    if not _answered(answers, "profil_utilisateur"):
        return "profil_utilisateur"

    profil_val = answers.get("profil_utilisateur", "")

    # Niveau 2 — Situation juridique
    # SAUT si le statut de résidence est déjà connu depuis la question initiale
    sit_q = _situation_q_for_profil(profil_val)
    sit_is_residence_question = sit_q in (
        "situation_juridique_particulier",
        "situation_juridique_salarie",
        "situation_juridique_retraite",
        "situation_juridique_etudiant",
    )
    if sit_q and not _answered(answers, sit_q):
        # Si la question contient déjà le statut TRE/Non-résident/Résident → saut
        if sit_is_residence_question and situation_from_question:
            # on ne pose pas la question — on continue au niveau 3
            pass
        else:
            return sit_q

    sit_val = answers.get(sit_q or "", "") or (situation_from_question or "")
    is_entrepreneur_profil = _is_entrepreneur(profil_val)

    # Niveau 3 — Objet de la demande (toujours demandé après situation)
    if not _answered(answers, "objet_demande"):
        return "objet_demande"

    # Niveau 4 — Contexte (Entrepreneur / Investisseur seulement, ou objet investissement)
    objet_val = _normalize(answers.get("objet_demande", ""))
    is_investment_objet = any(
        k in objet_val for k in ("prime", "investissement", "avantage")
    ) or _INVESTMENT_VAGUE_RE.search(objet_val) is not None

    # Pour les Sociétés, le contexte secteur/localisation n'est pas demandé
    is_societe_profil = _is_societe(profil_val)
    need_context = (is_entrepreneur_profil or is_investment_objet) and not is_societe_profil

    if need_context:
        if not _answered(answers, "secteur") and not _SECTOR_RE.search(n_question):
            return "secteur"
        if not _answered(answers, "localisation") and not _LOCATION_RE.search(n_question):
            return "localisation"

    return None


# ---------------------------------------------------------------------------
# API publique
# ---------------------------------------------------------------------------

_LEGAL_SIGNAL_RE = re.compile(
    r"avantage|fiscal|tva|exoneration|investissement|prime|impot|"
    r"societe|entreprise|code\s+des\s+changes|douane|revenu|"
    r"creation|creer|importer|transfert|devise|compte",
    re.I,
)

# Questions techniques précises (procédures, obligations) → pas de profilage
_TECHNICAL_SIGNAL_RE = re.compile(
    r"obligation|procedure|domiciliation|declaration|autorisation|"
    r"formalite|regle|modalite|condition|delai|taux|calcul",
    re.I,
)

# Introductions personnelles sans objet légal → profilage générique
_PERSONAL_INTRO_RE = re.compile(
    r"(?:je\s+suis|en\s+tant\s+que|comme|en\s+qualite\s+de)\s+"
    r"(?:un\s+|une\s+|le\s+|la\s+)?(?:salari|retraite|etudiant|particulier|expatrie|citoyen)",
    re.I,
)


def profile_type(question: str) -> str:
    """Type de profil à compléter."""
    if is_question_sufficiently_precise(question):
        return "sufficient"
    n = _normalize(question)
    if _TRE_RE.search(n):
        return "tre"
    if _EXONERATION_RE.search(n) and not _PERSON_TYPE_RE.search(n):
        return "exoneration"
    if _INVESTMENT_VAGUE_RE.search(n) and not (
        _INVESTMENT_TYPE_RE.search(n) and _SECTOR_RE.search(n)
    ):
        return "investment"
    if _FISCAL_ADVANTAGES_RE.search(n) and not _SECTOR_RE.search(n):
        return "fiscal_advantages"
    if re.search(r"quels?\s+(?:sont\s+)?(?:mes\s+)?avantages", n) and len(n.split()) < 18:
        return "fiscal_advantages"
    # Introduction personnelle sans objet légal → profilage générique
    if _PERSONAL_INTRO_RE.search(n) and not _LEGAL_SIGNAL_RE.search(n):
        return "generic"
    # Question courte sans signal juridique ni signal technique → profilage générique
    if (
        not _LEGAL_SIGNAL_RE.search(n)
        and not _TECHNICAL_SIGNAL_RE.search(n)
        and len(n.split()) < 20
        and re.search(r"\bje\s+suis\b|\bmon\b|\bma\b|\bmes\b", n)
    ):
        return "generic"
    return "sufficient"


# Arbre interne : next-field par profil_type (pour les profils non-hiérarchiques)

def _next_field_for_exoneration(answers: Dict[str, str]) -> Optional[str]:
    for field in ["type_personne", "statut_resident"]:
        if not _answered(answers, field):
            return field
    return None


def _next_field_for_investment(answers: Dict[str, str]) -> Optional[str]:
    for field in ["type_investissement", "localisation", "activite"]:
        if not _answered(answers, field):
            return field
    return None


_PROFILE_PRIORITIES: Dict[str, List[str]] = {
    "tre": ["profil_utilisateur", "objet_demande", "secteur", "localisation"],
    "fiscal_advantages": ["secteur"],
    "investment": ["type_investissement", "localisation", "activite"],
    "exoneration": ["type_personne", "statut_resident"],
    "generic": ["profil_utilisateur", "objet_demande", "secteur", "localisation"],
}


def required_questions(
    profile_type_key: str,
    question: str = "",
    answers: Optional[Dict[str, str]] = None,
) -> List[ProfileQuestion]:
    """Questions à poser selon le LegalCase et le gain d'information."""
    answers = dict(answers or {})
    if profile_type_key == "sufficient":
        return []

    from investment_engine.agents.legal_guidance import (
        get_next_guidance_question,
        build_case_for_guidance,
        is_dossier_sufficient,
    )

    if is_dossier_sufficient(question, answers):
        return []

    if profile_type_key != "exoneration":
        gq = get_next_guidance_question(question, answers)
        if gq is not None and gq.field_id not in answers:
            return [gq.to_profile_question()]

    # Dossier économique établi → pas de question générique supplémentaire
    if profile_type_key in ("tre", "generic", "fiscal_advantages"):
        case = build_case_for_guidance(question, answers)
        if case.has_economic_context():
            return []

    if profile_type_key in ("tre", "fiscal_advantages", "generic"):
        next_field = _next_field_hierarchical(answers, question)
    elif profile_type_key == "investment":
        next_field = _next_field_for_investment(answers)
    elif profile_type_key == "exoneration":
        next_field = _next_field_for_exoneration(answers)
    else:
        next_field = _next_field_hierarchical(answers, question)

    if not next_field:
        return []
    q = _QUESTION_BANK.get(next_field)
    return [q] if q else []


def missing_fields(profile: LegalProfile) -> List[str]:
    """Champs encore manquants pour compléter le profil."""
    if profile.status == "complete" or profile.profile_type == "sufficient":
        return []
    if profile_complete(profile):
        return []

    missing: List[str] = []
    answers = dict(profile.answers or {})
    while True:
        qs = required_questions(profile.profile_type, profile.issue, answers)
        if not qs:
            break
        field_id = qs[0].id
        if field_id in missing:
            break
        missing.append(field_id)
        answers[field_id] = "__pending__"
    return missing


def profile_complete(profile: LegalProfile) -> bool:
    """True si le profil est suffisant pour une réponse ciblée."""
    if profile.profile_type == "sufficient":
        return True
    if profile.status == "complete":
        return True
    return len(required_questions(profile.profile_type, profile.issue, profile.answers)) == 0


def needs_profile(question: str, answers: Optional[Dict[str, str]] = None) -> bool:
    """True si des informations complémentaires sont indispensables."""
    profile = build_legal_profile(question, answers)
    return profile.status == "incomplete"


def build_legal_profile(
    question: str,
    answers: Optional[Dict[str, str]] = None,
) -> LegalProfile:
    """Construit le profil juridique utilisateur."""
    answers = dict(answers or {})
    ptype = profile_type(question)

    if ptype == "sufficient":
        return LegalProfile(
            status="complete",
            profile_type="sufficient",
            issue=question,
            missing_information=[],
            questions=[],
            answers=answers,
            confidence=0.95,
        )

    questions = required_questions(ptype, question, answers)
    missing = [q.id for q in questions]
    if not questions:
        all_missing = missing_fields(
            LegalProfile(
                status="incomplete",
                profile_type=ptype,
                issue=question,
                answers=answers,
            )
        )
        missing = all_missing

    if not questions and not missing:
        return LegalProfile(
            status="complete",
            profile_type=ptype,
            issue=question,
            missing_information=[],
            questions=[],
            answers=answers,
            confidence=0.85,
        )

    confidence = max(0.25, 0.75 - 0.1 * len(missing_fields(
        LegalProfile(status="incomplete", profile_type=ptype, issue=question, answers=answers)
    )))

    return LegalProfile(
        status="incomplete",
        profile_type=ptype,
        issue=question,
        missing_information=missing,
        questions=questions,
        answers=answers,
        confidence=confidence,
    )


def enrich_question_with_profile(question: str, profile: LegalProfile) -> str:
    """Enrichit la question avec les réponses profil pour affiner la fusion."""
    if not profile.answers:
        return question
    parts = [question.strip()]
    labels = {
        "profil_utilisateur": "Profil",
        "situation_juridique_particulier": "Situation juridique",
        "situation_juridique_salarie": "Situation juridique",
        "situation_juridique_retraite": "Situation juridique",
        "situation_juridique_etudiant": "Situation juridique",
        "situation_juridique_societe": "Type de société",
        "objet_demande": "Objet",
        "secteur": "Secteur",
        "localisation": "Localisation",
        "type_investissement": "Type d'investissement",
        "activite": "Activité",
        "forme_juridique": "Forme juridique",
        "type_personne": "Type de personne",
        "statut_resident": "Statut de résidence",
    }
    for key, value in profile.answers.items():
        if value and value not in ("placeholder", "__pending__"):
            label = labels.get(key, key)
            parts.append(f"{label} : {value}")
    return " ".join(parts)


def profile_clarification_intro(profile: LegalProfile) -> List[str]:
    """Introduction pour le renderer."""
    from investment_engine.agents.legal_guidance import get_next_guidance_question

    gq = get_next_guidance_question(profile.issue, profile.answers)
    lines = [
        "La réponse dépend d'informations qui ne figurent pas encore dans votre dossier juridique.",
        "",
    ]
    if gq and gq.justification:
        lines.append(gq.justification)
        lines.append("")
    lines.append("Pour déterminer quels régimes sont applicables, une précision est nécessaire :")
    lines.append("")
    return lines
