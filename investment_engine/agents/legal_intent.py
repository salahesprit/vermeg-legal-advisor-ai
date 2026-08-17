"""Étape 2 — extraction des intentions juridiques (totalement indépendant du RAG).

Pipeline :
  Question → profil → mentions explicites → inférence métier → contextes négatifs → LegalIntent

L'inférence métier déduit les intentions juridiques à partir du sens de la question
(ex. « créer une entreprise industrielle » → investment + company_creation + industry),
sans jamais inférer un projet économique depuis le seul profil TRE.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set

from investment_engine.agents.legal_profile_extractor import LegalUserProfile, extract_legal_profile


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


@dataclass
class LegalIntent:
    """Intentions établies par la question (mentions + inférence métier, pas le profil seul)."""

    investment: bool = False
    company_creation: bool = False
    tourism_project: bool = False
    industry_project: bool = False
    renewable_energy: bool = False
    agriculture: bool = False
    export: bool = False
    import_activity: bool = False
    sme: bool = False
    startup: bool = False
    tax: bool = False
    customs: bool = False
    vat: bool = False
    exchange: bool = False
    foreign_currency: bool = False
    own_foreign_currency: bool = False
    code_changes: bool = False
    salary: bool = False
    retirement: bool = False
    personal: bool = False
    tre: bool = False
    equipment_purchase: bool = False
    regional_development_zone: bool = False
    study_project: bool = False
    value_added_growth: bool = False
    equipment_eligibility: bool = False
    admin_authorization: bool = False
    investment_agreement: bool = False
    economic_activity: bool = False
    business_project: bool = False
    real_estate: bool = False
    employment: bool = False

    negated: Set[str] = field(default_factory=set)
    active_keys: List[str] = field(default_factory=list)
    deduced_keys: List[str] = field(default_factory=list)
    profile: Optional[LegalUserProfile] = None

    def is_negated(self, key: str) -> bool:
        return key in self.negated

    def has(self, key: str) -> bool:
        """True si l'intention est établie (mention ou inférence métier) et non négée."""
        aliases = {
            "tourism": "tourism_project",
            "tourism_project": "tourism_project",
            "industry": "industry_project",
            "industry_project": "industry_project",
            "sector_industry": "industry_project",
            "renewable_energy": "renewable_energy",
            "regional_development_zone": "regional_development_zone",
            "zdr": "regional_development_zone",
            "foreign_exchange": "exchange",
            "foreign_currency": "foreign_currency",
            "own_foreign_currency": "own_foreign_currency",
            "code_changes": "code_changes",
            "SME": "sme",
            "startup": "startup",
            "import": "import_activity",
            "import_activity": "import_activity",
            "retirement": "retirement",
            "salary": "salary",
            "equipment_purchase": "equipment_purchase",
            "study_project": "study_project",
            "value_added_growth": "value_added_growth",
            "equipment_eligibility": "equipment_eligibility",
            "admin_authorization": "admin_authorization",
            "investment_agreement": "investment_agreement",
            "economic_activity": "economic_activity",
            "business_project": "business_project",
            "investment": "investment",
            "company_creation": "company_creation",
            "export": "export",
            "agriculture": "agriculture",
            "tre": "tre",
            "personal": "personal",
            "tax": "tax",
            "customs": "customs",
            "vat": "vat",
            "employment": "employment",
            "real_estate": "real_estate",
        }
        attr = aliases.get(key, key)
        if self.is_negated(attr):
            return False
        if attr == "code_changes":
            return bool(self.code_changes or self.exchange)
        return bool(getattr(self, attr, False))

    def to_dict(self) -> Dict[str, bool]:
        return {
            "investment": self.investment,
            "company_creation": self.company_creation,
            "tourism_project": self.tourism_project,
            "industry_project": self.industry_project,
            "renewable_energy": self.renewable_energy,
            "agriculture": self.agriculture,
            "export": self.export,
            "import_activity": self.import_activity,
            "SME": self.sme,
            "startup": self.startup,
            "tax": self.tax,
            "customs": self.customs,
            "VAT": self.vat,
            "exchange": self.exchange,
            "foreign_currency": self.foreign_currency,
            "own_foreign_currency": self.own_foreign_currency,
            "code_changes": self.code_changes,
            "salary": self.salary,
            "retirement": self.retirement,
            "personal": self.personal,
            "tre": self.tre,
            "equipment_purchase": self.equipment_purchase,
            "regional_development_zone": self.regional_development_zone,
            "study_project": self.study_project,
            "value_added_growth": self.value_added_growth,
            "equipment_eligibility": self.equipment_eligibility,
            "economic_activity": self.economic_activity,
            "business_project": self.business_project,
        }


def _extract_explicit_intents(question: str, profile: LegalUserProfile) -> LegalIntent:
    """Mentions littérales dans la question (texte normalisé sans accents)."""
    qn = _normalize(question or "")

    investment = bool(
        re.search(
            r"projet\s+d['']?investissement|investissement\s+eligible|"
            r"investir(?:\s+en\s+tunisie)?|souhaite\s+investir|"
            r"\binvestissement\b|\binvestir\b|"
            r"agrement\s+d['']?investissement|"
            r"realiser\s+un\s+projet\s+d['']?investissement|"
            r"implantation\s+(?:d['']?un\s+)?projet\s+d['']?investissement|"
            r"avantages?\s+a\s+l['']?investissement",
            qn,
        )
    )
    company_creation = bool(
        re.search(
            r"creer\s+(?:une\s+)?(?:societe|entreprise)|creation\s+d['']?(?:entreprise|societe)|"
            r"implanter\s+(?:une\s+)?entreprise|lancer\s+(?:une\s+)?activite\s+economique|"
            r"monter\s+(?:une\s+)?(?:societe|entreprise)|souhaite\s+creer|"
            r"je\s+cree(?:r)?\s+(?:une\s+)?(?:societe|entreprise)",
            qn,
        )
    )
    tourism_project = bool(
        re.search(
            r"projet\s+tourist|activite\s+tourist|hotel|hotellerie|"
            r"hebergement\s+tourist|secteur\s+tourist",
            qn,
        )
    )
    industry_project = bool(
        re.search(
            r"projet\s+industr|activite\s+industr|entreprise\s+industri|"
            r"secteur\s+industri|\busine\b|usine",
            qn,
        )
    )
    renewable_energy = bool(
        re.search(r"projet\s+(?:d['']?)?energies?\s+renouvelables?|photovoltaique|eolien|solaire", qn)
    )
    agriculture = bool(re.search(r"projet\s+agricol|agroindustriel|activite\s+agricol", qn))
    export = bool(
        re.search(
            r"exportatric|exportateur|totalement\s+exportatric|activite\s+exportatric|\bexporter\b",
            qn,
        )
    )
    import_activity = bool(
        re.search(
            r"\bimporter\b|\bimport(?:ation|ateur|er)\b|import\s+de\b|"
            r"importation\s+de\s+(?:biens|equipements?|materiel)",
            qn,
        )
    )
    sme = bool(re.search(r"\bpme\b|petites\s+et\s+moyennes\s+entreprises", qn))
    startup = bool(re.search(r"\bstartup\b|jeune\s+entreprise", qn))
    equipment_purchase = bool(
        re.search(
            r"equipement|biens?\s+d['']?equipement|"
            r"acquisition\s+d['']?equipements?|materiel\s+d['']?investissement|"
            r"importer\s+des\s+equipements?",
            qn,
        )
    )
    regional_development_zone = bool(
        re.search(
            r"zone\s+de\s+developpement\s+regional|\bimplant(?:ation|er)\s+en\s+zdr|\bzdr\b|"
            r"dans\s+une\s+zone\s+de\s+developpement\s+regional",
            qn,
        )
    )
    real_estate = bool(re.search(r"projet\s+immobilier|promotion\s+immobiliere|logement", qn))

    tax = bool(re.search(r"\bimpot\b|fiscal|fiscaux|fiscales|\birpp\b|\bis\b", qn))
    customs = bool(re.search(r"douane|douanier|importation\s+de\s+biens", qn))
    vat = bool(re.search(r"\btva\b|valeur\s+ajoutee", qn))
    exchange = bool(
        re.search(
            r"devise|devises|change|transfert|transferer|rapatriement|compte\s+en\s+devise|"
            r"code\s+des\s+changes|domiciliation|banque\s+agreee",
            qn,
        )
    )
    foreign_currency = bool(re.search(r"devise|devises|monnaie\s+etrangere|ressources\s+en\s+devises", qn))
    own_foreign_currency = bool(
        re.search(
            r"mes\s+propres\s+devises|fonds\s+propres|devises\s+personnelles|"
            r"avec\s+mes\s+devises|capitaux\s+propres\s+en\s+devises|"
            r"financer\s+(?:avec|par)\s+(?:mes\s+)?devises",
            qn,
        )
    )
    code_changes = bool(re.search(r"code\s+des\s+changes|obligations?\s+(?:du\s+)?code\s+des\s+changes", qn))

    study_project = bool(
        re.search(
            r"\betude\b|\betudes\b|faisabilite|etude\s+technique|etude\s+economique|"
            r"etude\s+prealable|audit\s+de\s+projet",
            qn,
        )
    )
    value_added_growth = bool(
        re.search(
            r"valeur\s+ajoutee|augmentation\s+(?:de\s+la\s+)?valeur|competitivite|"
            r"croissance\s+(?:du\s+)?ca|productivite|valeur\s+ajoutee",
            qn,
        )
    )
    equipment_eligibility = bool(
        re.search(
            r"equipements?\s+eligibles?|liste.{0,40}equipements?|"
            r"equipements?\s+admis|equipements?\s+prevus\s+par\s+les\s+textes",
            qn,
        )
    )
    admin_authorization = bool(re.search(r"agrement\s+(?:obtenu|accorde|delivre)|autorisation\s+accordee", qn))
    investment_agreement = bool(re.search(r"agrement\s+d['']?investissement\s+(?:obtenu|accorde)", qn))

    salary = profile.employee
    retirement = profile.retiree
    tre = profile.tre
    personal = profile.natural_person
    employment = profile.employee or bool(re.search(r"\bemploi\b|travailleur", qn))

    return LegalIntent(
        investment=investment,
        company_creation=company_creation,
        tourism_project=tourism_project,
        industry_project=industry_project,
        renewable_energy=renewable_energy,
        agriculture=agriculture,
        export=export,
        import_activity=import_activity,
        sme=sme,
        startup=startup,
        tax=tax,
        customs=customs,
        vat=vat,
        exchange=exchange,
        foreign_currency=foreign_currency,
        own_foreign_currency=own_foreign_currency,
        code_changes=code_changes,
        salary=salary,
        retirement=retirement,
        personal=personal,
        tre=tre,
        equipment_purchase=equipment_purchase,
        regional_development_zone=regional_development_zone,
        study_project=study_project,
        value_added_growth=value_added_growth,
        equipment_eligibility=equipment_eligibility,
        admin_authorization=admin_authorization,
        investment_agreement=investment_agreement,
        real_estate=real_estate,
        employment=employment,
        profile=profile,
    )


def _has_economic_project_context(intent: LegalIntent) -> bool:
    """Signaux d'un projet économique réellement décrit dans la question."""
    return any(
        (
            intent.investment,
            intent.company_creation,
            intent.tourism_project,
            intent.industry_project,
            intent.export,
            intent.sme,
            intent.startup,
            intent.equipment_purchase,
            intent.regional_development_zone,
            intent.agriculture,
            intent.renewable_energy,
        )
    )


def apply_business_inference(question: str, intent: LegalIntent) -> LegalIntent:
    """Infère les intentions juridiques implicites à partir du sens métier de la question.

    Exemples :
      créer une entreprise        → company_creation + investment
      entreprise industrielle     → industry_project + investment
      importer des équipements    → import_activity + equipment_purchase + customs
      zone de développement       → regional_development_zone (+ investment si projet)
      mes propres devises         → own_foreign_currency + exchange + code_changes
    """
    qn = _normalize(question or "")

    if re.search(r"entreprise\s+industri|secteur\s+industri|activite\s+industri", qn):
        intent.industry_project = True
        if re.search(r"je\s+cree(?:r)?|creer\s+(?:une\s+)?entreprise|creation", qn):
            intent.company_creation = True

    if re.search(r"\bimporter\b|\bimport(?:ation|ateur|er)\b", qn):
        intent.import_activity = True

    if re.search(r"\bexporter\b", qn):
        intent.export = True

    if re.search(r"transferer|transfert\s+(?:d['']?)?(?:argent|fonds|devises)", qn):
        intent.exchange = True
        intent.foreign_currency = True

    if re.search(r"equipement|importer\s+des\s+equipements?|\bmateriel\b", qn):
        intent.equipment_purchase = True

    if re.search(
        r"mes\s+propres\s+devises|fonds\s+propres|devises\s+personnelles|"
        r"avec\s+mes\s+(?:propres\s+)?devises|financer\s+(?:avec|par)\s+(?:mes\s+)?devises",
        qn,
    ):
        intent.own_foreign_currency = True
        intent.foreign_currency = True
        intent.exchange = True
        intent.code_changes = True

    if re.search(r"code\s+des\s+changes", qn):
        intent.code_changes = True
        intent.exchange = True

    if re.search(r"zone\s+de\s+developpement\s+regional|\bzdr\b", qn):
        intent.regional_development_zone = True

    if re.search(r"entreprise\s+(?:totalement\s+)?exportatric", qn):
        intent.export = True

    if re.search(r"implant(?:ee|ation|er)", qn) and intent.regional_development_zone:
        intent.investment = True

    # --- Inférences métier (question → contexte juridique) ---

    if intent.company_creation:
        intent.investment = True

    if intent.industry_project:
        intent.investment = True

    if intent.tourism_project or intent.agriculture or intent.renewable_energy:
        intent.investment = True

    if intent.regional_development_zone and (
        intent.company_creation
        or intent.industry_project
        or intent.equipment_purchase
        or intent.import_activity
    ):
        intent.investment = True

    if intent.import_activity and intent.equipment_purchase:
        intent.customs = True
        if intent.company_creation or intent.industry_project or re.search(r"\bmon\s+projet\b|\bce\s+projet\b", qn):
            intent.investment = True

    if re.search(r"\bmon\s+projet\b|\bce\s+projet\b", qn) and _has_economic_project_context(intent):
        intent.investment = True

    if re.search(r"avantages?\s+a\s+l['']?investissement", qn) and _has_economic_project_context(intent):
        intent.investment = True

    if intent.own_foreign_currency and _has_economic_project_context(intent):
        intent.exchange = True
        intent.code_changes = True

    return intent


def apply_negative_contexts(profile: LegalUserProfile, intent: LegalIntent) -> LegalIntent:
    """Déduit les contextes négatifs pour éviter les faux positifs (profil seul, sans projet)."""
    negated: Set[str] = set()

    def _negate(*keys: str) -> None:
        for key in keys:
            negated.add(key)
            if hasattr(intent, key):
                setattr(intent, key, False)

    economic = _has_economic_project_context(intent)

    if profile.student:
        _negate(
            "investment", "company_creation", "tourism_project", "industry_project",
            "renewable_energy", "agriculture", "export", "sme", "startup",
            "equipment_purchase", "regional_development_zone",
            "import_activity", "foreign_currency", "own_foreign_currency", "code_changes",
        )

    if profile.retiree and not profile.entrepreneur and not profile.investor and not economic:
        _negate(
            "investment", "company_creation", "tourism_project", "industry_project",
            "export", "sme", "startup", "equipment_purchase",
        )

    if profile.employee and not economic and not profile.entrepreneur and not profile.investor:
        _negate(
            "company_creation", "tourism_project", "industry_project",
            "export", "sme", "startup",
        )

    if profile.tre and not economic and not profile.entrepreneur and not profile.investor:
        _negate(
            "investment", "company_creation", "tourism_project", "industry_project",
            "renewable_energy", "agriculture", "export", "sme", "startup",
            "equipment_purchase", "regional_development_zone", "import_activity",
        )

    if profile.natural_person and not profile.legal_entity:
        if not intent.sme and not intent.startup:
            _negate("sme", "startup")

    intent.negated = negated
    intent.active_keys = [k for k, v in intent.to_dict().items() if v]
    return intent


class IntentExtractor:
    """Extracteur d'intentions juridiques — construit le dossier puis retourne l'intent."""

    def extract(self, question: str, project: Optional[Any] = None) -> LegalIntent:
        from investment_engine.agents.legal_case_builder import build_legal_case

        return build_legal_case(question, project).intent


def extract_legal_intent(question: str, project: Optional[Any] = None) -> LegalIntent:
    """Point d'entrée — dossier juridique complet puis intentions synchronisées."""
    return IntentExtractor().extract(question, project)
