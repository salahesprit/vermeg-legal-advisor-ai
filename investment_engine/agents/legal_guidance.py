"""Moteur de guidage adaptatif — entretien juridique basé sur le LegalCase.

Pipeline :
  Question (+ réponses) → LegalCase → blocking_facts manquants
  → fait au poids juridique maximal → UNE question
  → mise à jour LegalCase → recalcul

Sélectionne la question qui maximise la progression du raisonnement juridique
(condition principale → secondaire → administrative), pas le simple gain d'info.

Ne modifie jamais le pipeline RAG.
"""

from __future__ import annotations

import copy
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from investment_engine.agents.base import ProfileQuestion
from investment_engine.agents.legal_case import LegalCase
from investment_engine.agents.legal_case_builder import build_legal_case
from investment_engine.agents.legal_interview import (
    BRANCH_ALL_ADVANTAGES,
    BRANCH_COMPANY,
    BRANCH_EMPLOYMENT,
    BRANCH_EXCHANGE,
    BRANCH_IMPORT,
    BRANCH_INVESTMENT,
    BRANCH_PERSONAL_FISCAL,
    BRANCH_STUDENT,
    BRANCH_TRE_GATE,
    BRANCH_VAGUE,
    CANONICAL_ADVANTAGE_REQUIREMENTS,  # noqa: F401 — réexport
    FACT_TO_QUESTION_FIELD,
    GOAL_IMPORT,
    GOAL_TRE_ADVANTAGES,
    GOAL_VAGUE,
    InterviewFrame,
    build_interview_frame,
    compute_blocking_fact_scores,
    detect_primary_goal,
    dossier_allows_advantage_qualification,
    goal_is_satisfied,
    question_serves_primary_goal,
    resolve_branch_from_cadre,
    select_next_blocking_fact,
)

_SECTOR_KEYS = (
    "sme", "startup", "export", "industry_project",
    "tourism_project", "agriculture", "renewable_energy",
)

_ZDR_SENSITIVE = ("industry_project", "tourism_project")


@dataclass
class GuidanceQuestion:
    """Question de clarification avec justification juridique."""

    field_id: str
    prompt: str
    options: List[str]
    justification: str = ""
    information_gain: int = 0
    legal_weight: int = 0
    resolves_facts: List[str] = field(default_factory=list)

    def to_profile_question(self) -> ProfileQuestion:
        return ProfileQuestion(
            id=self.field_id,
            prompt=self.prompt,
            options=list(self.options),
            priority=1,
        )


def _q(**kwargs) -> GuidanceQuestion:
    return GuidanceQuestion(**kwargs)


_GUIDANCE_TEMPLATES: Dict[str, GuidanceQuestion] = {
    "cadre_juridique": _q(
        field_id="cadre_juridique",
        prompt="Dans quel cadre souhaitez-vous connaître vos avantages ?",
        options=[
            "Investissement en Tunisie",
            "Création d'entreprise",
            "Activité professionnelle (salarié)",
            "Études",
            "Fiscalité personnelle",
            "Importation / Douanes",
            "Opérations de change / transfert de devises",
            "Je souhaite connaître tous les avantages",
        ],
        justification=(
            "Le statut TRE seul ne détermine pas le régime applicable. "
            "Les avantages dépendent du cadre juridique (investissement, emploi, "
            "fiscalité, importation, changes…). Sans ce contexte, aucun domaine "
            "ne peut encore être examiné."
        ),
        information_gain=100,
        legal_weight=100,
        resolves_facts=[],
    ),
    "cadre_juridique_choix": _q(
        field_id="cadre_juridique_choix",
        prompt=(
            "Les avantages d'un TRE dépendent du domaine juridique concerné. "
            "Merci de préciser le cadre qui vous intéresse :"
        ),
        options=[
            "Investissement en Tunisie",
            "Création d'entreprise",
            "Activité professionnelle (salarié)",
            "Études",
            "Fiscalité personnelle",
            "Importation / Douanes",
            "Opérations de change / transfert de devises",
        ],
        justification=(
            "Il n'existe pas de liste unique d'avantages TRE : chaque domaine "
            "(investissement, emploi, fiscalité, importation, changes…) ouvre "
            "un régime juridique distinct."
        ),
        information_gain=100,
        legal_weight=100,
        resolves_facts=[],
    ),
    "has_investment": _q(
        field_id="has_investment",
        prompt="Avez-vous un projet d'investissement ?",
        options=[
            "Oui",
            "Non — situation personnelle / fiscale",
            "Non — activité professionnelle",
            "Non — importation de biens",
        ],
        justification=(
            "Sans projet d'investissement, la plupart des primes et avantages "
            "fiscaux liés à l'investissement deviennent immédiatement non applicables."
        ),
        resolves_facts=["investment"],
        legal_weight=100,
        information_gain=100,
    ),
    "has_company_creation": _q(
        field_id="has_company_creation",
        prompt="Votre projet consiste-t-il à créer une entreprise ?",
        options=["Oui", "Non"],
        justification=(
            "La création d'entreprise est une condition légale pour plusieurs primes "
            "(PME, startup…) et permet de qualifier le régime applicable."
        ),
        resolves_facts=["company_creation", "investment"],
        legal_weight=95,
        information_gain=95,
    ),
    "domaine_juridique": _q(
        field_id="domaine_juridique",
        prompt="Votre demande concerne quel domaine juridique ?",
        options=[
            "Investissement",
            "Fiscalité",
            "TVA",
            "Douanes",
            "Code des changes",
            "Autre",
        ],
        justification=(
            "Sans identifier le domaine (investissement, fiscalité, TVA, changes…), "
            "aucun régime juridique ne peut être examiné."
        ),
        information_gain=6,
    ),
    "profil_juridique": _q(
        field_id="profil_juridique",
        prompt="Quel est votre profil ?",
        options=[
            "Particulier",
            "Entreprise / Société",
            "Tunisien Résidant à l'Étranger (TRE)",
            "Investisseur",
            "Étudiant",
            "Retraité",
        ],
        justification="Le profil du demandeur conditionne l'applicabilité de nombreux avantages.",
        information_gain=4,
    ),
    "objectif_juridique": _q(
        field_id="objectif_juridique",
        prompt="Quel est votre objectif principal ?",
        options=[
            "Créer une entreprise",
            "Investir",
            "Importer",
            "Exporter",
            "Acheter un bien",
            "Transférer des fonds",
            "Autre",
        ],
        justification="L'objectif précise le régime juridique applicable.",
        information_gain=5,
    ),
    "situation_tre": _q(
        field_id="situation_tre",
        prompt="Dans quel cadre souhaitez-vous connaître vos avantages ?",
        options=[
            "Investissement en Tunisie",
            "Activité professionnelle (salarié)",
            "Importation de biens ou équipements",
            "Situation personnelle / fiscalité",
        ],
        justification=(
            "Pour un TRE, le cadre juridique (investissement, emploi, importation, "
            "fiscalité…) doit être identifié avant tout examen d'avantages."
        ),
        information_gain=100,
        legal_weight=100,
        resolves_facts=[],
    ),
    "revenus_etrangers": _q(
        field_id="revenus_etrangers",
        prompt="Percevez-vous des revenus de source étrangère ?",
        options=["Oui", "Non", "Je ne sais pas"],
        justification=(
            "La fiscalité applicable à un salarié TRE dépend notamment "
            "de l'existence de revenus de source étrangère."
        ),
        information_gain=80,
        legal_weight=80,
    ),
    "fiscalite_salarie": _q(
        field_id="fiscalite_salarie",
        prompt="Votre question porte-t-elle sur la fiscalité de vos revenus salariaux ?",
        options=["Oui", "Non — autre aspect", "Je ne sais pas"],
        justification=(
            "Préciser si la demande concerne la fiscalité salariale permet "
            "d'orienter l'analyse vers les textes pertinents."
        ),
        information_gain=70,
        legal_weight=70,
    ),
    "nature_etudes": _q(
        field_id="nature_etudes",
        prompt="Quelle est la nature de vos études ou de votre formation ?",
        options=[
            "Études universitaires en Tunisie",
            "Formation professionnelle",
            "Études à l'étranger financées depuis la Tunisie",
            "Autre",
        ],
        justification=(
            "Le régime applicable aux étudiants TRE dépend de la nature "
            "des études et du mode de financement."
        ),
        information_gain=75,
        legal_weight=75,
        resolves_facts=["study_project"],
    ),
    "paiement_devises": _q(
        field_id="paiement_devises",
        prompt="Les frais d'études sont-ils payés en devises ?",
        options=["Oui", "Non", "Je ne sais pas"],
        justification=(
            "Le paiement en devises peut activer des règles du Code des changes "
            "et des régimes fiscaux spécifiques."
        ),
        information_gain=70,
        legal_weight=70,
    ),
    "project_type": _q(
        field_id="project_type",
        prompt="Quel est le type ou le secteur de votre projet ?",
        options=[
            "PME",
            "Startup",
            "Industrie",
            "Agriculture",
            "Tourisme",
            "Export",
            "Autre",
        ],
        justification=(
            "Le secteur et la taille du projet déterminent les primes "
            "(PME, startup, ZDR, export…) examinables."
        ),
        resolves_facts=["sme", "startup", "export", "industry_project", "agriculture", "tourism_project"],
        information_gain=4,
        legal_weight=75,
    ),
    "regional_development_zone": _q(
        field_id="regional_development_zone",
        prompt="Le projet est-il implanté dans une zone de développement régional (ZDR) ?",
        options=["Oui", "Non", "Je ne sais pas"],
        justification=(
            "La prime de développement régional et plusieurs avantages fiscaux "
            "dépendent de l'implantation en ZDR."
        ),
        resolves_facts=["regional_development_zone"],
        information_gain=3,
        legal_weight=90,
    ),
    "forme_juridique": _q(
        field_id="forme_juridique",
        prompt="Intervenez-vous en tant que personne physique ou via une société ?",
        options=["Personne physique", "Société / personne morale"],
        justification="Certaines primes et formalités diffèrent selon la forme juridique.",
        information_gain=2,
        legal_weight=20,
    ),
    "export_activity": _q(
        field_id="export_activity",
        prompt="Le projet sera-t-il exportateur ?",
        options=["Oui", "Non", "Je ne sais pas"],
        justification="Les avantages exportateurs nécessitent une activité exportatrice confirmée.",
        resolves_facts=["export"],
        information_gain=2,
        legal_weight=80,
    ),
    "tva_cadre": _q(
        field_id="tva_cadre",
        prompt="Dans quel cadre souhaitez-vous l'exonération de TVA ?",
        options=["Investissement", "Importation", "Exportation", "Autre opération"],
        justification="Les exonérations de TVA varient selon le type d'opération.",
        information_gain=3,
    ),
    "tva_operation": _q(
        field_id="tva_operation",
        prompt="Quel type de bien ou de service est concerné ?",
        options=["Biens d'équipement", "Matériel informatique", "Prestation de service", "Autre"],
        justification="L'éligibilité à l'exonération dépend de la nature du bien ou service.",
        information_gain=2,
    ),
    "import_investisseur": _q(
        field_id="import_investisseur",
        prompt="Agissez-vous en qualité d'investisseur ?",
        options=["Oui", "Non", "Je ne sais pas"],
        justification="Les avantages à l'importation d'équipements visent surtout les investisseurs.",
        information_gain=2,
        legal_weight=100,
    ),
    "import_projet": _q(
        field_id="import_projet",
        prompt="Le matériel est-il destiné à un projet d'investissement ?",
        options=["Oui", "Non", "Je ne sais pas"],
        justification="La suspension de TVA et les primes d'équipement supposent un projet d'investissement.",
        information_gain=3,
        legal_weight=100,
        resolves_facts=["investment"],
    ),
    "import_type_materiel": _q(
        field_id="import_type_materiel",
        prompt="Quel type de matériel souhaitez-vous importer ?",
        options=["Biens d'équipement", "Matériel informatique", "Véhicule", "Autre"],
        justification="L'éligibilité dépend de la nature du matériel importé.",
        information_gain=2,
        legal_weight=85,
        resolves_facts=["equipment_purchase"],
    ),
    "export_entreprise": _q(
        field_id="export_entreprise",
        prompt="Agissez-vous au nom d'une entreprise ?",
        options=["Oui", "Non"],
        justification="Les avantages exportateurs s'appliquent aux entreprises exportatrices.",
        information_gain=2,
    ),
    "export_totale": _q(
        field_id="export_totale",
        prompt="Votre entreprise sera-t-elle totalement exportatrice ?",
        options=["Oui", "Non", "Je ne sais pas"],
        justification="Le statut d'entreprise totalement exportatrice ouvre des régimes spécifiques.",
        resolves_facts=["export"],
        information_gain=3,
        legal_weight=80,
    ),
    "tourism_investisseur_origine": _q(
        field_id="tourism_investisseur_origine",
        prompt="Quel est votre profil d'investisseur ?",
        options=[
            "Investisseur tunisien",
            "Tunisien Résidant à l'Étranger (TRE)",
            "Investisseur étranger",
        ],
        justification="Les incitations touristiques peuvent varier selon l'origine de l'investisseur.",
        information_gain=2,
        legal_weight=25,
    ),
    "tourism_financement": _q(
        field_id="tourism_financement",
        prompt="Quel est le mode de financement envisagé ?",
        options=[
            "Fonds propres en devises",
            "Fonds propres en dinars",
            "Crédit bancaire",
            "Autre / Je ne sais pas",
        ],
        justification="Le financement conditionne les avantages liés aux changes et à l'investissement.",
        information_gain=2,
        legal_weight=25,
    ),
    "transfert_objectif": _q(
        field_id="transfert_objectif",
        prompt="Quel est votre objectif ?",
        options=[
            "Transférer des fonds",
            "Recevoir des fonds",
            "Compte en devises",
            "Rapatrier des revenus",
            "Autre",
        ],
        justification=(
            "Les obligations du Code des changes dépendent de l'objectif "
            "(transfert, réception, compte en devises, rapatriement)."
        ),
        information_gain=100,
        legal_weight=100,
    ),
    "exchange_compte_devises": _q(
        field_id="exchange_compte_devises",
        prompt="Disposez-vous ou souhaitez-vous ouvrir un compte en devises ?",
        options=["Oui — j'en dispose déjà", "Oui — je souhaite en ouvrir un", "Non", "Je ne sais pas"],
        justification=(
            "Le régime du compte en devises conditionne les opérations "
            "autorisées au titre du Code des changes."
        ),
        information_gain=80,
        legal_weight=80,
    ),
    "exchange_rapatriement": _q(
        field_id="exchange_rapatriement",
        prompt="S'agit-il d'un rapatriement de revenus ou de fonds vers la Tunisie ?",
        options=["Oui — rapatriement de revenus", "Oui — rapatriement d'autres fonds", "Non", "Je ne sais pas"],
        justification=(
            "Le rapatriement de revenus ou de fonds déclenche des règles "
            "spécifiques du Code des changes."
        ),
        information_gain=75,
        legal_weight=75,
    ),
    "exchange_autorisation": _q(
        field_id="exchange_autorisation",
        prompt="L'opération nécessite-t-elle une autorisation de change ?",
        options=["Oui", "Non", "Je ne sais pas"],
        justification=(
            "Certaines opérations de change sont soumises à autorisation "
            "préalable ; d'autres sont libres sous conditions."
        ),
        information_gain=70,
        legal_weight=70,
    ),
    "statut_residence_transfert": _q(
        field_id="statut_residence_transfert",
        prompt="Quel est votre statut de résidence ?",
        options=[
            "Résident en Tunisie",
            "Tunisien Résidant à l'Étranger (TRE)",
            "Non-résident",
        ],
        justification="Le statut de résidence détermine les régimes de change applicables.",
        information_gain=2,
    ),
    "transfert_nature": _q(
        field_id="transfert_nature",
        prompt="S'agit-il d'un transfert lié à un investissement ou d'un transfert personnel ?",
        options=["Lié à un investissement", "Transfert personnel", "Je ne sais pas"],
        justification="La qualification juridique du transfert fixe les formalités exigées.",
        information_gain=2,
    ),
    "situation_economique": _q(
        field_id="situation_economique",
        prompt="Votre demande concerne quel type de situation ?",
        options=[
            "Création d'une entreprise",
            "Investissement dans un projet",
            "Activité professionnelle (salarié)",
            "Achat d'un bien immobilier",
            "Fiscalité personnelle",
            "Autre",
        ],
        justification=(
            "Sans préciser la nature de votre projet ou situation, "
            "il est impossible de déterminer quels régimes juridiques sont applicables."
        ),
        information_gain=5,
    ),
    "study_project": _q(
        field_id="study_project",
        prompt="Votre demande concerne-t-elle une étude ou une mission de faisabilité ?",
        options=["Oui", "Non"],
        justification="La prime des études ne s'applique qu'à un projet d'études éligible.",
        resolves_facts=["study_project"],
        information_gain=1,
        legal_weight=50,
    ),
    "forme_societe": _q(
        field_id="forme_societe",
        prompt="Quelle forme de société souhaitez-vous constituer ?",
        options=[
            "SARL",
            "SUARL",
            "SA",
            "SNC",
            "SCS",
            "Peu importe / vue d'ensemble",
        ],
        justification=(
            "Le Code des sociétés commerciales prévoit des formalités de constitution "
            "distinctes selon la forme sociale (capital minimum, nombre d'associés, "
            "organes de gestion, commissaire aux comptes)."
        ),
        information_gain=90,
        legal_weight=90,
    ),
}

_ANSWER_ENRICHMENT: Dict[str, Dict[str, str]] = {
    "cadre_juridique": {
        "investissement en tunisie": "Je souhaite réaliser un projet d'investissement.",
        "creation d'entreprise": "Je souhaite créer une entreprise.",
        "activite professionnelle": "Je suis salarié.",
        "salarie": "Je suis salarié.",
        "etudes": "Je suis étudiant.",
        "fiscalite personnelle": "Quels sont mes avantages fiscaux personnels ?",
        "importation": "Je souhaite importer du matériel.",
        "douanes": "Je souhaite importer du matériel.",
        "operations de change": "Je veux transférer de l'argent vers la Tunisie.",
        "transfert de devises": "Je veux transférer de l'argent vers la Tunisie.",
        "tous les avantages": "",
    },
    "cadre_juridique_choix": {
        "investissement en tunisie": "Je souhaite réaliser un projet d'investissement.",
        "creation d'entreprise": "Je souhaite créer une entreprise.",
        "activite professionnelle": "Je suis salarié.",
        "salarie": "Je suis salarié.",
        "etudes": "Je suis étudiant.",
        "fiscalite personnelle": "Quels sont mes avantages fiscaux personnels ?",
        "importation": "Je souhaite importer du matériel.",
        "douanes": "Je souhaite importer du matériel.",
        "operations de change": "Je veux transférer de l'argent vers la Tunisie.",
        "transfert de devises": "Je veux transférer de l'argent vers la Tunisie.",
    },
    "has_investment": {
        "oui": "Je souhaite réaliser un projet d'investissement.",
        "non — situation personnelle": "Quels sont mes avantages fiscaux personnels ?",
        "non — activite professionnelle": "Je suis salarié.",
        # Ne PAS injecter un projet d'importation : ce n'est qu'une négation d'investissement
        "non — importation": "Je n'ai pas de projet d'investissement.",
    },
    "has_company_creation": {
        "oui": "Je souhaite créer une entreprise.",
        "non": "",
    },
    "domaine_juridique": {
        "investissement": "Je souhaite réaliser un projet d'investissement.",
        "fiscalite": "Quels sont mes avantages fiscaux ?",
        "fiscalite": "Quels sont mes avantages fiscaux ?",
        "tva": "Question relative à la TVA.",
        "douanes": "Question relative aux douanes.",
        "code des changes": "Question relative au code des changes.",
        "changes": "Question relative au code des changes.",
    },
    "profil_juridique": {
        "particulier": "Je suis un particulier.",
        "entreprise": "Je suis une entreprise.",
        "societe": "Je suis une société.",
        "tre": "Je suis un Tunisien Résidant à l'Étranger.",
        "tunisien residant a l'etranger": "Je suis un Tunisien Résidant à l'Étranger.",
        "investisseur": "Je suis investisseur.",
        "etudiant": "Je suis étudiant.",
        "retraite": "Je suis retraité.",
    },
    "objectif_juridique": {
        "creer une entreprise": "Je souhaite créer une entreprise.",
        "investir": "Je souhaite investir en Tunisie.",
        "importer": "Je souhaite importer du matériel.",
        "exporter": "Je souhaite exporter mes produits.",
        "acheter un bien": "Projet d'achat immobilier.",
        "transferer des fonds": "Je veux transférer de l'argent vers la Tunisie.",
    },
    "situation_tre": {
        "oui": "Je souhaite investir en Tunisie.",
        "investissement": "Je souhaite investir en Tunisie.",
        "activite professionnelle": "Je suis salarié.",
        "importation": "Je n'ai pas de projet d'investissement.",
        "situation personnelle": "Quels sont mes avantages fiscaux personnels ?",
        "fiscalite": "Quels sont mes avantages fiscaux personnels ?",
    },
    "situation_economique": {
        "creation d'une entreprise": "Je souhaite créer une entreprise.",
        "creation d'une entreprise": "Je souhaite créer une entreprise.",
        "investissement dans un projet": "Je souhaite réaliser un projet d'investissement.",
        "activite professionnelle": "Je suis salarié.",
        "fiscalite personnelle": "Quels sont mes avantages fiscaux personnels ?",
        "achat d'un bien immobilier": "Projet immobilier.",
    },
    "revenus_etrangers": {
        "oui": "Je perçois des revenus de source étrangère.",
        "non": "Je ne perçois pas de revenus de source étrangère.",
    },
    "fiscalite_salarie": {
        "oui": "Ma question porte sur la fiscalité de mes revenus salariaux.",
        "non": "",
    },
    "nature_etudes": {
        "etudes universitaires": "Études universitaires en Tunisie.",
        "formation professionnelle": "Formation professionnelle.",
        "etudes a l'etranger": "Études à l'étranger.",
    },
    "paiement_devises": {
        "oui": "Les frais d'études sont payés en devises.",
        "non": "Les frais d'études ne sont pas payés en devises.",
    },
    "regional_development_zone": {
        "oui": "Le projet est implanté dans une zone de développement régional.",
        "oui, en zdr": "Le projet est implanté dans une zone de développement régional.",
        "non": "Le projet est hors zone de développement régional.",
        "non, hors zdr": "Le projet est hors zone de développement régional.",
    },
    "project_type": {
        "pme": "Je crée une PME.",
        "startup": "Je crée une startup.",
        "export": "Entreprise exportatrice.",
        "industrie": "Entreprise industrielle.",
        "agriculture": "Projet agricole.",
        "tourisme": "Projet touristique.",
    },
    "export_activity": {"oui": "Activité exportatrice.", "non": ""},
    "export_totale": {"oui": "Entreprise totalement exportatrice.", "non": ""},
    "tva_cadre": {
        "investissement": "Exonération TVA dans le cadre d'un investissement.",
        "importation": "Exonération TVA à l'importation.",
        "exportation": "Exonération TVA pour exportation.",
    },
    "tva_operation": {
        "biens d'equipement": "Importation de biens d'équipement.",
        "materiel informatique": "Importation de matériel informatique.",
    },
    "import_investisseur": {"oui": "Je suis investisseur.", "non": ""},
    "import_projet": {
        "oui": "Le matériel est destiné à un projet d'investissement.",
        "non": "",
    },
    "import_type_materiel": {
        "biens d'equipement": "Importation de biens d'équipement.",
        "materiel informatique": "Importation de matériel informatique.",
        "vehicule": "Importation de véhicule.",
    },
    "export_entreprise": {"oui": "Je suis une entreprise.", "non": "Je suis un particulier."},
    "transfert_objectif": {
        "transferer des fonds": "Je souhaite transférer des fonds.",
        "recevoir des fonds": "Je souhaite recevoir des fonds.",
        "compte en devises": "Je souhaite un compte en devises.",
        "rapatrier des revenus": "Je souhaite rapatrier des revenus.",
        "investissement": "Transfert pour un investissement.",
        "aide familiale": "Transfert personnel.",
        "usage personnel": "Transfert personnel.",
        "activite professionnelle": "Transfert pour activité professionnelle.",
    },
    "exchange_compte_devises": {
        "oui": "Je dispose ou souhaite un compte en devises.",
        "non": "Je n'ai pas de compte en devises.",
    },
    "exchange_rapatriement": {
        "oui": "Il s'agit d'un rapatriement de fonds vers la Tunisie.",
        "non": "",
    },
    "exchange_autorisation": {
        "oui": "L'opération peut nécessiter une autorisation de change.",
        "non": "",
    },
    "statut_residence_transfert": {
        "resident en tunisie": "Je suis résident en Tunisie.",
        "tre": "Je suis un Tunisien Résidant à l'Étranger.",
        "non-resident": "Je suis non-résident.",
    },
    "transfert_nature": {
        "investissement": "Transfert pour investissement.",
        "transfert personnel": "Transfert personnel.",
        "lie a un investissement": "Transfert pour investissement.",
    },
    "tourism_investisseur_origine": {
        "investisseur tunisien": "Investisseur tunisien.",
        "tre": "Je suis un Tunisien Résidant à l'Étranger.",
        "investisseur etranger": "Investisseur étranger.",
    },
    "tourism_financement": {
        "fonds propres en devises": "Financement avec mes propres devises.",
        "fonds propres en dinars": "Financement en dinars.",
    },
    "forme_juridique": {
        "personne physique": "Je suis une personne physique.",
        "societe": "Je suis une société.",
        "personne morale": "Je suis une personne morale.",
    },
    "study_project": {"oui": "Projet d'études et faisabilité.", "non": ""},
    "forme_societe": {
        "sarl": "Société à responsabilité limitée (SARL).",
        "suarl": "Société unipersonnelle à responsabilité limitée (SUARL).",
        "sa": "Société anonyme (SA).",
        "snc": "Société en nom collectif (SNC).",
        "scs": "Société en commandite simple (SCS).",
        "peu importe": "",
        "vue d'ensemble": "",
    },
}

_DOMAIN_FLOWS: Dict[str, Tuple[str, ...]] = {
    "vague": ("domaine_juridique", "profil_juridique", "objectif_juridique"),
    "vat": ("tva_cadre", "tva_operation"),
    "import": ("import_type_materiel", "import_investisseur", "import_projet"),
    "export": ("export_entreprise", "export_totale", "project_type"),
    "exchange": (
        "transfert_objectif",
        "exchange_compte_devises",
        "exchange_rapatriement",
        "exchange_autorisation",
    ),
    "employment": ("revenus_etrangers", "fiscalite_salarie"),
    "student": ("nature_etudes", "paiement_devises"),
    "investment": ("project_type", "regional_development_zone", "export_activity"),
    "company_creation": ("project_type", "regional_development_zone", "export_activity"),
}


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


def _question_template(field_id: str) -> GuidanceQuestion:
    return copy.copy(_GUIDANCE_TEMPLATES[field_id])


def _is_maximally_vague(case: LegalCase) -> bool:
    qn = _normalize(case.question)
    if case.has_economic_context() or case.has("tre"):
        return False
    vague_re = (
        r"\bmes\s+droits\b",
        r"avantages?\s+dont\s+je\s+peux",
        r"^quels\s+sont\s+(?:mes\s+)?avantages\s*\??$",
        r"que\s+prevoi[t\s]",
        r"^je\s+voudrais\s+savoir\b",
    )
    return any(re.search(p, qn) for p in vague_re)


def _is_precise_question(case: LegalCase, raw_question: str = "") -> bool:
    qn = _normalize(raw_question or case.question)
    from investment_engine.comparison_request import detect_comparison_request

    if detect_comparison_request(raw_question or case.question) is not None:
        return True
    patterns = (
        r"exportateur",
        r"totalement\s+exportatric",
        r"\bzdr\b",
        r"zone\s+de\s+developpement\s+regional",
        r"\bstartup\b",
        r"art(?:icle)?\.?\s*\d+",
        r"domiciliation\s+bancaire",
        r"prime\s+de\s+developpement",
        r"loi\s+n",
        r"cumul",
        r"\btaux\b",
        r"taux\s+standard",
        r"bareme|tranche",
        r"pourcentage",
        r"combien",
        r"montant",
        r"exonerations?\s+applicables?",
        r"taux\s+de\s+tva",
    )
    return any(re.search(p, qn) for p in patterns)


def _detect_domain(case: LegalCase, answered: Optional[set] = None) -> str:
    qn = _normalize(case.question)
    answered = answered or set()

    if "domaine_juridique" in answered and "objectif_juridique" not in answered:
        return "vague"
    if _is_maximally_vague(case) and "objectif_juridique" not in answered:
        return "vague"

    if case.has("vat") or re.search(r"\btva\b|exoneration\s+(?:de\s+)?tva", qn):
        if re.search(r"\b(?:taux|standard|combien|pourcentage|bar[èe]me|quelles?\s+sont\s+les\s+exonerations?)\b", qn):
            return "generic"
        return "vat"
    if case.has("import_activity") and re.search(r"\bimport", qn):
        return "import"
    if case.has("export") or re.search(r"\bexporter\b", qn):
        return "export"
    if (
        re.search(r"transferer|transfert\s+(?:d['']?)?(?:argent|fonds|devises)", qn)
        or (case.has("exchange") and re.search(r"devise|change|transfert", qn) and not case.has("export"))
    ):
        return "exchange"
    if case.has("tourism_project") and re.search(r"hotel|tourist|hebergement", qn):
        return "tourism"
    if case.has("company_creation") and re.search(r"creer|creation\s+d", qn):
        return "company_creation"
    if case.has("investment"):
        return "investment"
    if case.has("import_activity") or case.has("equipment_purchase"):
        return "import"
    if case.has("tre"):
        return "tre"
    if _is_maximally_vague(case):
        return "vague"
    return "generic"


def _has_sector(case: LegalCase) -> bool:
    return any(case.has(k) for k in _SECTOR_KEYS)


def _needs_zdr(case: LegalCase) -> bool:
    """ZDR est une condition principale dès qu'il y a investissement + projet/entreprise."""
    if any(case.has(k) for k in _ZDR_SENSITIVE):
        return True
    return case.has("investment") and case.has("company_creation")


def _fact_explicit(case: LegalCase, key: str) -> bool:
    """True seulement si le fait est EXPLICIT dans la question (pas déduit / inféré)."""
    from investment_engine.agents.legal_case import EXPLICIT

    return case.get_certainty(key) == EXPLICIT


def _skip_field(field_id: str, case: LegalCase, answered: set) -> bool:
    if field_id in answered:
        return True
    # Ne jamais reposer une question si le fait qu'elle résout est déjà EXPLICITE
    tmpl = _GUIDANCE_TEMPLATES.get(field_id)
    if tmpl is not None:
        for fact_key in getattr(tmpl, "resolves_facts", None) or []:
            if _fact_explicit(case, fact_key):
                return True
    if field_id == "regional_development_zone":
        if case.has("regional_development_zone"):
            return True
        if not _needs_zdr(case):
            return True
        if case.has("investment") and not _has_sector(case):
            return True
    if field_id == "forme_juridique":
        if case.has("company_creation") or case.has("investment"):
            return True
    if field_id == "export_activity":
        if case.has("export") or case.has("tourism_project"):
            return True
    if field_id == "project_type" and _has_sector(case):
        return True
    if field_id in ("has_investment", "situation_tre", "import_projet") and _fact_explicit(
        case, "investment"
    ):
        return True
    if field_id == "import_type_materiel" and _fact_explicit(case, "equipment_purchase"):
        return True
    if field_id == "import_investisseur":
        qn = _normalize(case.question or "")
        if re.search(
            r"\binvestisseur\b|en\s+tant\s+qu['']investisseur|je\s+suis\s+(?:un[e]?\s+)?investisseur",
            qn,
        ):
            return True
    if field_id == "transfert_objectif":
        qn = _normalize(case.question or "")
        if re.search(
            r"(?:ouvrir|ouvre|ouvrirai|compte)\s+.{0,40}compte\s+(?:en\s+)?devises|"
            r"compte\s+(?:en\s+)?devises|"
            r"je\s+(?:vais|souhaite|compte|veux)\s+ouvrir\s+un\s+compte",
            qn,
        ):
            return True
    if field_id == "exchange_compte_devises":
        qn = _normalize(case.question or "")
        if re.search(r"compte\s+(?:en\s+)?devises|ouvrir\s+un\s+compte", qn):
            return True
    if field_id == "export_totale" and _fact_explicit(case, "export"):
        return True
    if field_id == "export_entreprise":
        qn = _normalize(case.question or "")
        if _fact_explicit(case, "company_creation") or re.search(
            r"entreprise|societe|creer|creation",
            qn,
        ):
            if re.search(r"exportatric|exportateur|totalement\s+export", qn):
                return True
    if field_id == "tourism_investisseur_origine" and (
        case.has("tre") or case.has("company_creation")
    ):
        return True
    return False


def _next_in_flow(
    flow: Tuple[str, ...],
    case: LegalCase,
    answered: set,
) -> Optional[GuidanceQuestion]:
    for field_id in flow:
        if _skip_field(field_id, case, answered):
            continue
        return _question_template(field_id)
    return None


def _question_for_blocking_fact(
    fact_key: str,
    case: LegalCase,
    answered: set,
) -> Optional[GuidanceQuestion]:
    field_id = FACT_TO_QUESTION_FIELD.get(fact_key)
    if not field_id:
        return None
    if fact_key == "investment" and case.has("tre"):
        field_id = "has_investment"
    if field_id in answered or _skip_field(field_id, case, answered):
        return None
    if field_id not in _GUIDANCE_TEMPLATES:
        return None

    q = _question_template(field_id)
    score = compute_blocking_fact_scores(case).get(fact_key)
    if score:
        q.legal_weight = score.legal_weight
        q.information_gain = score.legal_weight + score.advantages_blocked
        q.justification = (
            f"Ce fait (poids juridique {score.legal_weight}) conditionne "
            f"{score.advantages_blocked} avantage(s) : "
            + ", ".join(score.blocked_labels[:3])
            + ("…" if len(score.blocked_labels) > 3 else "")
            + "."
        )
    return q


def _merge_legacy_context(context: Dict[str, str]) -> Dict[str, str]:
    merged = dict(context or {})
    objet = merged.get("objet_demande", "")
    if objet and "situation_economique" not in merged and "domaine_juridique" not in merged:
        o = _normalize(objet)
        if "investissement" in o or "prime" in o:
            merged["situation_economique"] = "Investissement dans un projet"
            merged.setdefault("domaine_juridique", "Investissement")
            merged.setdefault("has_investment", "Oui")
        elif "fiscal" in o or "avantage" in o:
            merged["situation_economique"] = "Fiscalité personnelle"
            merged.setdefault("domaine_juridique", "Fiscalité")
        elif "tva" in o:
            merged.setdefault("domaine_juridique", "TVA")
        elif "douane" in o:
            merged.setdefault("domaine_juridique", "Douanes")
        elif "change" in o:
            merged.setdefault("domaine_juridique", "Code des changes")

    profil = merged.get("profil_utilisateur", "")
    if profil and "profil_juridique" not in merged:
        merged["profil_juridique"] = profil
    if profil and "Entrepreneur" in profil and "situation_economique" not in merged:
        merged.setdefault("situation_economique", "Investissement dans un projet")
        merged.setdefault("has_investment", "Oui")

    secteur = merged.get("secteur_investissement") or merged.get("secteur", "")
    if secteur and "project_type" not in merged:
        merged["project_type"] = secteur

    loc = merged.get("localisation", "")
    if loc and "regional_development_zone" not in merged:
        ln = _normalize(loc)
        if "zdr" in ln or ln.startswith("oui"):
            merged["regional_development_zone"] = "Oui"
        elif ln.startswith("non"):
            merged["regional_development_zone"] = "Non"

    inv_type = merged.get("type_investissement", "")
    if inv_type and "project_type" not in merged:
        merged["project_type"] = inv_type

    if merged.get("situation_economique") and "situation_tre" not in merged:
        merged["situation_tre"] = merged["situation_economique"]
    if merged.get("situation_tre") and "has_investment" not in merged:
        st = _normalize(merged["situation_tre"])
        if "invest" in st or st.startswith("oui"):
            merged["has_investment"] = "Oui"
        elif "personnel" in st or "fiscal" in st:
            merged["has_investment"] = "Non — situation personnelle / fiscale"
        elif "salari" in st or "profession" in st:
            merged["has_investment"] = "Non — activité professionnelle"
        elif "import" in st:
            merged["has_investment"] = "Non — importation de biens"

    # Synthèse cadre_juridique depuis anciennes réponses (rétrocompatibilité)
    if "cadre_juridique" not in merged:
        inv = merged.get("has_investment") or merged.get("situation_tre") or merged.get("situation_economique") or ""
        if inv and inv not in ("__answered__", "__pending__", "placeholder"):
            rn = _normalize(inv)
            if rn.startswith("oui") or ("invest" in rn and not rn.startswith("non")):
                merged["cadre_juridique"] = "Investissement en Tunisie"
            elif "creation" in rn or "entreprise" in rn:
                merged["cadre_juridique"] = "Création d'entreprise"
            elif "salari" in rn or "profession" in rn:
                merged["cadre_juridique"] = "Activité professionnelle (salarié)"
            elif "etude" in rn:
                merged["cadre_juridique"] = "Études"
            elif "personnel" in rn or "fiscal" in rn:
                merged["cadre_juridique"] = "Fiscalité personnelle"
            elif "import" in rn or "douane" in rn:
                merged["cadre_juridique"] = "Importation / Douanes"
            elif "change" in rn or "devise" in rn:
                merged["cadre_juridique"] = "Opérations de change / transfert de devises"
            elif rn.startswith("non"):
                merged["cadre_juridique"] = "Fiscalité personnelle"

    # Cadre → has_investment pour AnswerFilter / LegalCase
    cadre_raw = merged.get("cadre_juridique_choix") or merged.get("cadre_juridique") or ""
    if cadre_raw and "has_investment" not in merged:
        branch = resolve_branch_from_cadre(cadre_raw)
        if branch == BRANCH_INVESTMENT:
            merged["has_investment"] = "Oui"
        elif branch == BRANCH_COMPANY:
            merged["has_investment"] = "Oui"
            merged.setdefault("has_company_creation", "Oui")
        elif branch == BRANCH_PERSONAL_FISCAL:
            merged["has_investment"] = "Non — situation personnelle / fiscale"
        elif branch == BRANCH_EMPLOYMENT:
            merged["has_investment"] = "Non — activité professionnelle"
        elif branch == BRANCH_IMPORT:
            merged["has_investment"] = "Non — importation de biens"
        elif branch in (BRANCH_STUDENT, BRANCH_EXCHANGE):
            merged["has_investment"] = "Non — situation personnelle / fiscale"

    return merged


def enrich_question_with_guidance_answers(question: str, answers: Dict[str, str]) -> str:
    answers = _merge_legacy_context(answers)
    parts = [question.strip()]
    for field_id, raw in (answers or {}).items():
        if not raw or raw in ("__pending__", "placeholder"):
            continue
        if field_id.startswith("__"):
            continue
        mapping = _ANSWER_ENRICHMENT.get(field_id, {})
        rn = _normalize(raw)
        phrase = mapping.get(rn)
        if not phrase:
            # Préférer la clé la plus longue (évite « import » ⊂ « operations de change »)
            best_key = ""
            best_val = ""
            for key, val in mapping.items():
                if key in rn or rn in key:
                    if len(key) > len(best_key):
                        best_key = key
                        best_val = val
            phrase = best_val or None
        if phrase:
            parts.append(phrase)
        else:
            # Ne pas injecter le libellé brut des options cadre (évite faux positifs RAG)
            if field_id not in ("cadre_juridique", "cadre_juridique_choix"):
                parts.append(raw)
    return " ".join(p for p in parts if p).strip()


def build_case_for_guidance(
    question: str,
    answers: Optional[Dict[str, str]] = None,
    project=None,
) -> LegalCase:
    enriched = enrich_question_with_guidance_answers(question, answers or {})
    return build_legal_case(enriched, project)


def _answered_guidance_fields(answers: Optional[Dict[str, str]]) -> set:
    answered: set = set()
    for key, raw in (answers or {}).items():
        if raw and raw not in ("__pending__", "placeholder") and not key.startswith("__"):
            answered.add(key)
    return answered


def _domain_dossier_complete(domain: str, answered: set, case: LegalCase) -> bool:
    flow = _DOMAIN_FLOWS.get(domain, ())
    if not flow:
        return False
    for field_id in flow:
        if _skip_field(field_id, case, answered):
            continue
        return False
    return True


# ---------------------------------------------------------------------------
# Questions procédurales : aucune clarification générique
# ---------------------------------------------------------------------------

# Seuls champs autorisés quand question_type == procedure : ceux qui déterminent
# QUELLE procédure s'applique. Tout le reste (avantages fiscaux, investissement,
# gouvernorat, statut de résidence, secteur…) est hors sujet pour une démarche.
_PROCEDURE_SCOPED_FIELDS = frozenset(
    {
        "forme_societe",       # constitution : formalités distinctes par forme sociale
        "tva_cadre",           # quelle opération ouvre l'exonération demandée
        "tva_operation",
        "transfert_objectif",  # quelle opération de change est engagée
    }
)

_COMPANY_CREATION_RE = re.compile(
    r"\bcre\w*\s+(?:d['\u2019]\s*)?(?:une?\s+)?(?:entreprise|societe|boite)"
    r"|creation\s+(?:d['\u2019]\s*)?(?:une?\s+)?(?:entreprise|societe)"
    r"|constitu\w*\s+(?:d['\u2019]\s*)?(?:une?\s+)?(?:entreprise|societe)"
    r"|immatricul\w*"
    r"|registre\s+(?:national\s+)?(?:des?\s+)?(?:entreprises|commerce)",
    re.I,
)

_COMPANY_FORM_RE = re.compile(
    r"\bsarl\b|\bsuarl\b|\bsnc\b|\bscs\b|\bsca\b|\bs\.?a\.?\b"
    r"|societe\s+anonyme|responsabilite\s+limitee|unipersonnelle"
    r"|nom\s+collectif|commandite",
    re.I,
)

# Éléments dont la procédure de constitution dépend réellement de la forme sociale
_FORM_SENSITIVE_RE = re.compile(
    r"capital\s+(?:social\s+)?minim|montant\s+du\s+capital"
    r"|nombre\s+(?:minimum\s+)?d['\u2019]?(?:associes|actionnaires)"
    r"|commissaire\s+aux\s+comptes|conseil\s+d['\u2019]?administration"
    r"|quelle\s+forme|forme\s+(?:juridique|sociale)|selon\s+(?:la\s+)?forme",
    re.I,
)


def question_type_is_procedure(question: str) -> bool:
    """True quand `question_type == procedure` (forme procédurale, hors comparaison)."""
    from investment_engine.comparison_request import detect_comparison_request
    from investment_engine.response_intent import is_procedure_form_question

    if not question:
        return False
    if detect_comparison_request(question) is not None:
        return False
    return is_procedure_form_question(question)


def procedure_specific_question(
    question: str,
    answers: Optional[Dict[str, str]] = None,
) -> Optional[GuidanceQuestion]:
    """Unique clarification tolérée sur une procédure : laquelle appliquer.

    Retourne la question de forme sociale seulement si la procédure demandée
    diffère réellement selon la forme (capital minimum, organes, associés…)
    et que la forme n'est ni écrite dans la question ni déjà répondue.
    """
    answered = _answered_guidance_fields(answers)
    if "forme_societe" in answered:
        return None
    n = _normalize(question)
    if not _COMPANY_CREATION_RE.search(n):
        return None
    if _COMPANY_FORM_RE.search(n):
        return None
    if not _FORM_SENSITIVE_RE.search(n):
        return None
    return _question_template("forme_societe")


def _filter_for_procedure(
    question: str,
    answers: Optional[Dict[str, str]],
    candidate: Optional[GuidanceQuestion],
) -> Optional[GuidanceQuestion]:
    """Ne conserve, pour une procédure, qu'une question qui sélectionne la procédure."""
    proc_q = procedure_specific_question(question, answers)
    if proc_q is not None:
        return proc_q
    if candidate is not None and candidate.field_id in _PROCEDURE_SCOPED_FIELDS:
        return candidate
    return None


def select_guidance_question(
    case: LegalCase,
    answered_fields: Optional[set] = None,
    raw_question: str = "",
    answers: Optional[Dict[str, str]] = None,
) -> Optional[GuidanceQuestion]:
    """Sélectionne LA question utile au PrimaryGoal (jamais hors Goal).

    Préférer `select_guidance_question_with_answers` quand les réponses sont connues.
    """
    q = raw_question or case.question or ""
    if answers is not None:
        return select_guidance_question_with_answers(q, answers, case)
    # Sans valeurs de réponses : uniquement les clés ne suffisent pas à ouvrir une branche
    synthetic = {k: "__answered__" for k in (answered_fields or set())}
    return select_guidance_question_with_answers(q, synthetic, case)


def select_guidance_question_with_answers(
    question: str,
    answers: Optional[Dict[str, str]] = None,
    case: Optional[LegalCase] = None,
    allowed_flow_keys: Optional[set[str]] = None,
) -> Optional[GuidanceQuestion]:
    """Point d'entrée avec réponses réelles → PrimaryGoal + CurrentBranch corrects.

    Une question procédurale ne déclenche jamais de clarification générique :
    seul un champ qui sélectionne la procédure applicable est conservé.
    """
    candidate = _select_guidance_question_raw(
        question, answers, case, allowed_flow_keys=allowed_flow_keys,
    )
    if not question_type_is_procedure(question):
        return candidate
    return _filter_for_procedure(question, answers, candidate)


def _select_guidance_question_raw(
    question: str,
    answers: Optional[Dict[str, str]] = None,
    case: Optional[LegalCase] = None,
    allowed_flow_keys: Optional[set[str]] = None,
) -> Optional[GuidanceQuestion]:
    answers = _merge_legacy_context(dict(answers or {}))
    answered = _answered_guidance_fields(answers)
    case = case or build_case_for_guidance(question, answers)
    frame = build_interview_frame(question, answers)

    if _is_precise_question(case, question):
        return None

    if goal_is_satisfied(frame, case, answered, answers):
        return None

    goal = frame.primary_goal
    branch = frame.current_branch

    def _flow_allowed(flow_key: str) -> bool:
        return allowed_flow_keys is None or flow_key in allowed_flow_keys

    # --- TRE : arbres métier strictement cloisonnés (jamais de mélange) ---
    if goal.kind == GOAL_TRE_ADVANTAGES:
        if branch in (BRANCH_TRE_GATE,):
            if "cadre_juridique" not in answered:
                return _question_template("cadre_juridique")
            return None

        if branch == BRANCH_ALL_ADVANTAGES:
            return None

        if branch == BRANCH_PERSONAL_FISCAL:
            return None

        _TRE_CLOSED_FLOWS = {
            BRANCH_EMPLOYMENT: "employment",
            BRANCH_STUDENT: "student",
            BRANCH_IMPORT: "import",
            BRANCH_EXCHANGE: "exchange",
            BRANCH_INVESTMENT: "investment",
            BRANCH_COMPANY: "company_creation",
        }
        flow_key = _TRE_CLOSED_FLOWS.get(branch)
        if flow_key:
            if not _flow_allowed(flow_key):
                return None
            q = _next_in_flow(_DOMAIN_FLOWS[flow_key], case, answered)
            if q is not None:
                # Garde-fou : jamais une question hors branche
                if question_serves_primary_goal(q.field_id, frame):
                    return q
                return None
            return None

        # Branche TRE inconnue → stop (ne pas tomber dans un autre arbre)
        return None

    if goal.kind == GOAL_VAGUE or branch == BRANCH_VAGUE:
        if not _flow_allowed("vague"):
            return None
        q = _next_in_flow(_DOMAIN_FLOWS["vague"], case, answered)
        if q is not None and question_serves_primary_goal(q.field_id, frame):
            return q
        return None

    goal_to_domain = {
        "vat": "vat",
        "import": "import",
        "export": "export",
        "exchange": "exchange",
    }
    if goal.kind in goal_to_domain:
        domain = goal_to_domain[goal.kind]
        if not _flow_allowed(domain):
            return None
        q = _next_in_flow(_DOMAIN_FLOWS[domain], case, answered)
        if q is not None and question_serves_primary_goal(q.field_id, frame):
            return q
        if _domain_dossier_complete(domain, answered, case):
            return None
        return None

    if branch == BRANCH_INVESTMENT or goal.kind in ("investment", "company_creation"):
        flow_key = "company_creation" if goal.kind == "company_creation" else "investment"
        if not _flow_allowed(flow_key):
            return None
        if (
            case.has("investment")
            and _has_sector(case)
            and (
                case.has("regional_development_zone")
                or "regional_development_zone" in answered
                or not _needs_zdr(case)
            )
        ):
            if "export_activity" not in answered and not case.has("export"):
                if frame.allows_field("export_activity") or goal.kind != GOAL_TRE_ADVANTAGES:
                    eq = _question_template("export_activity")
                    if question_serves_primary_goal(eq.field_id, frame) or goal.kind != GOAL_TRE_ADVANTAGES:
                        return eq
            return None
        if dossier_allows_advantage_qualification(case):
            return None
        next_fact = select_next_blocking_fact(
            case, answered_fields=answered, frame=frame,
        )
        if next_fact:
            q = _question_for_blocking_fact(next_fact, case, answered)
            if q is not None and question_serves_primary_goal(q.field_id, frame):
                return q
        return None

    if goal.kind == "tourism":
        if not _flow_allowed("investment"):
            return None
        if "regional_development_zone" not in answered and not case.has("regional_development_zone"):
            q = _question_template("regional_development_zone")
            if question_serves_primary_goal(q.field_id, frame):
                return q
        return None

    if not case.has_economic_context():
        if allowed_flow_keys is not None:
            return None
        if answered & {
            "cadre_juridique",
            "has_investment",
            "situation_tre",
            "situation_economique",
        }:
            return None
        if case.has("salary"):
            return None
        if frame.allows_field("cadre_juridique"):
            return _question_template("cadre_juridique")
        if frame.allows_field("situation_economique"):
            return _question_template("situation_economique")

    return None


def is_dossier_sufficient(
    question: str,
    answers: Optional[Dict[str, str]] = None,
    project=None,
    allowed_flow_keys: Optional[set[str]] = None,
) -> bool:
    """True si le PrimaryGoal est atteint → lancer le RAG."""
    answers = _merge_legacy_context(dict(answers or {}))
    case = build_case_for_guidance(question, answers, project)
    answered = _answered_guidance_fields(answers)
    frame = build_interview_frame(question, answers)

    # Procédure : la démarche est directement recherchable, sauf si la procédure
    # elle-même reste à sélectionner (forme sociale, cadre de l'opération…).
    if question_type_is_procedure(question):
        return (
            select_guidance_question_with_answers(
                question, answers, case, allowed_flow_keys=allowed_flow_keys,
            )
            is None
        )

    if _is_precise_question(case, question):
        return True

    if goal_is_satisfied(frame, case, answered, answers):
        return True

    if (
        select_guidance_question_with_answers(
            question, answers, case, allowed_flow_keys=allowed_flow_keys,
        )
        is not None
    ):
        return False

    if (
        "domaine_juridique" in answered
        and "profil_juridique" in answered
        and "objectif_juridique" in answered
    ):
        return True

    if (
        case.has("investment")
        and _has_sector(case)
        and (
            case.has("regional_development_zone")
            or "regional_development_zone" in answered
            or not _needs_zdr(case)
        )
    ):
        return True

    if dossier_allows_advantage_qualification(case):
        return True

    # TRE : cadre non-investissement avec arbre spécialisé terminé → READY
    if frame.primary_goal.kind == GOAL_TRE_ADVANTAGES:
        if frame.current_branch == BRANCH_ALL_ADVANTAGES:
            return False
        if frame.current_branch == BRANCH_TRE_GATE:
            return False
        if frame.current_branch == BRANCH_PERSONAL_FISCAL:
            return True

    return False


def needs_guidance_clarification(
    question: str,
    answers: Optional[Dict[str, str]] = None,
    project=None,
) -> bool:
    answers = answers or {}
    return select_guidance_question_with_answers(question, answers) is not None


def get_next_guidance_question(
    question: str,
    answers: Optional[Dict[str, str]] = None,
    project=None,
    allowed_flow_keys: Optional[set[str]] = None,
) -> Optional[GuidanceQuestion]:
    # Filet : comparaisons juridiques → pas de questions TVA/exonération
    from investment_engine.comparison_request import detect_comparison_request

    if detect_comparison_request(question) is not None:
        return None

    answers = dict(answers or {})
    case = build_case_for_guidance(question, answers, project)
    return select_guidance_question_with_answers(
        question, answers, case, allowed_flow_keys=allowed_flow_keys,
    )


def guidance_question_for_field(field_id: str) -> Optional[GuidanceQuestion]:
    tpl = _GUIDANCE_TEMPLATES.get(field_id)
    return copy.copy(tpl) if tpl else None
