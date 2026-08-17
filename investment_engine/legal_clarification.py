"""Legal Reasoning Clarification Engine (Phase 8 — v2).

Architecture :
    Question + context
        → _build_state()  : extrait KnowledgeState (tout ce qu'on sait)
        → _can_answer()   : évalue si on a assez pour répondre
        → _most_informative_gap() : choisit LE champ qui réduit le plus l'ambiguïté
        → UNE seule ClarificationQuestion OU READY_TO_SEARCH

Aucun arbre fixe par intent. Le moteur raisonne à chaque appel
sur les informations disponibles et ne demande que ce qui est indispensable.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Dict, List, Optional

# ---------------------------------------------------------------------------
# Normalisation interne
# ---------------------------------------------------------------------------

def _n(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = text.replace("’", "'").replace("‘", "'").replace("`", "'")
    return re.sub(r"\s+", " ", text.lower()).strip()


# ---------------------------------------------------------------------------
# Constantes de statut
# ---------------------------------------------------------------------------

READY_TO_SEARCH = "READY_TO_SEARCH"
NEED_CLARIFICATION = "NEED_CLARIFICATION"


# ---------------------------------------------------------------------------
# Structures de données publiques
# ---------------------------------------------------------------------------

@dataclass
class ClarificationQuestion:
    """Une seule question de clarification avec ses options."""
    prompt: str
    options: List[str]
    field_id: str


@dataclass
class LegalQuestionAnalysis:
    """ClarificationResult (§3.1 / §4.1) — structured readiness, not search authority."""

    question: str
    status: str                         # READY_TO_SEARCH | NEED_CLARIFICATION
    intent: str = ""
    topic: str = ""
    identified_entities: List[str] = field(default_factory=list)
    missing_information: List[str] = field(default_factory=list)
    confidence: float = 1.0
    next_question: Optional[ClarificationQuestion] = None
    # Deprecated production name — debug_paraphrase only (Architecture D3 / §4.1).
    # MUST NOT bind as search / primary_query / Intent mint authority.
    enriched_question: str = ""
    knowledge_state: Optional["KnowledgeState"] = None

    @property
    def debug_paraphrase(self) -> str:
        """Non-authoritative paraphrase (former enriched_question)."""
        return self.enriched_question

    @property
    def original_question(self) -> str:
        return self.question

    @property
    def is_ready(self) -> bool:
        return self.status == READY_TO_SEARCH

    @property
    def needs_clarification(self) -> bool:
        return self.status == NEED_CLARIFICATION


# ---------------------------------------------------------------------------
# KnowledgeState — tout ce qu'on sait sur la demande
# ---------------------------------------------------------------------------

@dataclass
class KnowledgeState:
    """Représentation normalisée de tout ce qu'on sait.

    Chaque champ vaut None si inconnu, sinon une valeur normalisée.
    Sole writer: LegalClarificationEngine (§3.2, §5).
    """
    # Qui est l'utilisateur ?
    statut_residence: Optional[str] = None   # "TRE" | "resident" | "non_resident"
    profil_utilisateur: Optional[str] = None  # "salarie" | "entrepreneur" | "etudiant" | ...

    # Que veut-il savoir ?
    objet_demande: Optional[str] = None       # "fiscal" | "investissement" | "change" |
                                               # "tva" | "exoneration" | "douane" | "revenu" |
                                               # "importation" | "compte_devises"
    legal_topics: List[str] = field(default_factory=list)

    # Contexte projet (si pertinent)
    secteur: Optional[str] = None             # "industrie" | "agriculture" | "tic" | ...
    localisation: Optional[str] = None        # "zdr" | "hors_zdr"
    type_investissement: Optional[str] = None
    type_exoneration: Optional[str] = None    # "tva" | "is" | "douane" | "enregistrement"
    type_societe: Optional[str] = None        # "tunisienne" | "exportatrice" | "etrangere"

    # Faits explicitement exprimés (jamais déduits de façon incertaine)
    projet_investissement: Optional[bool] = None
    creation_entreprise: Optional[bool] = None
    entreprise_exportatrice: Optional[bool] = None
    type_bien: Optional[str] = None           # "biens_equipement" | "informatique" | "vehicule"
    import_activity: Optional[bool] = None
    investisseur: Optional[bool] = None

    # Indicateurs de précision directe (court-circuit immédiat)
    has_legal_ref: bool = False    # article, loi, décret explicite
    has_specific_entity: bool = False  # startup, PPP, zone franche, totalement exportatrice

    # Comparaison juridique A vs B (optional — default None preserves prior behaviour)
    comparison_mode: Optional[bool] = None
    comparison_kind: Optional[str] = None  # "legal" | "project" | …
    comparison_entity_a: Optional[str] = None
    comparison_entity_b: Optional[str] = None

    _frozen: bool = field(default=False, init=False, repr=False, compare=False)

    def __setattr__(self, name: str, value: object) -> None:
        if getattr(self, "_frozen", False):
            raise TypeError("KnowledgeState is immutable after READY")
        object.__setattr__(self, name, value)

    def freeze(self) -> "KnowledgeState":
        """Freeze the READY snapshot before it enters the control plane."""
        if not self._frozen:
            object.__setattr__(self, "legal_topics", tuple(self.legal_topics))
            object.__setattr__(self, "_frozen", True)
        return self

    @property
    def legal_object(self) -> Optional[str]:
        """Architecture name for objet_demande (SoT remains this state object)."""
        return self.objet_demande

    @property
    def known_count(self) -> int:
        fields = [
            self.statut_residence, self.profil_utilisateur, self.objet_demande,
            self.secteur, self.localisation, self.type_investissement,
            self.type_exoneration, self.type_societe, self.type_bien,
        ]
        count = sum(1 for f in fields if f is not None)
        for flag in (
            self.projet_investissement,
            self.creation_entreprise,
            self.entreprise_exportatrice,
            self.import_activity,
            self.investisseur,
        ):
            if flag is not None:
                count += 1
        return count


# ---------------------------------------------------------------------------
# Patterns de détection
# ---------------------------------------------------------------------------

# Références légales directes
_PAT_LEGAL_REF = re.compile(
    r"art(?:icle)?\.?\s*\d+|loi\s+n[°o]?\s*20\d{2}|"
    r"decret\s+n[°o]?\s*20\d{2}|loi\s+de\s+finances\s+20\d{2}|"
    r"code\s+des?\s+changes?",
    re.I,
)

# Entités spécifiques (suffisantes seules)
_PAT_SPECIFIC_ENTITY = re.compile(
    r"\bstartup\b|\bpme\b|\bzone\s+franche\b|\bppp\b|partenariat\s+public|"
    r"totalement\s+exportatric|prime\s+de\s+developpement|"
    r"prime\s+d\s*infrastructure|prime\s+d\s*investissement|"
    r"exportatric.{0,20}zdr|zdr.{0,20}exportatric",
    re.I,
)

# Termes techniques précis → court-circuit même sans entité spécifique
_PAT_TECHNICAL_PRECISE = re.compile(
    r"domiciliation\s+bancaire|obligation\s+de\s+domiciliation|"
    r"rapatriement\s+obligatoire|compte\s+professionnel\s+en\s+devises?|"
    r"declaration\s+douaniere|inspection\s+fiscale|controle\s+fiscal",
    re.I,
)

# Statut de résidence — tolérant aux fautes de frappe courantes
# (tunsien, tunisein, resident a etranger sans "l'", etc.)
_PAT_TRE = re.compile(
    r"\btre\b"
    r"|\btun[iz]?(?:isi|s|is)?(?:ien|ein|en|ne)?s?\s+(?:resid(?:ant|ent|e)?s?|vivant|habitant|de|a|à)\s+(?:l\s*['\u2019]?)?\s*etranger"
    r"|\btun[iz]?(?:isi|s|is)?(?:ien|ein|en|ne)?s?\s+(?:a|à|de)\s+(?:l\s*['\u2019]?)?\s*etranger"
    r"|\bresid\w*\s+tun[iz]?(?:isi|s|is)?(?:ien|ein|en|ne)?s?\s+(?:a|à)\s+(?:l\s*['\u2019]?)?\s*etranger"
    r"|\bresid(?:ant|ent|e)?s?\s+(?:a|à)\s+(?:l\s*['\u2019]?)?\s*etranger"
    r"|\bdiaspora\b|\bexpatrie\b",
    re.I,
)
_PAT_NON_RESIDENT = re.compile(r"non[- ]?resident", re.I)
_PAT_RESIDENT = re.compile(r"resident\s+en\s+tunisie|resident\s+tunisien", re.I)

# Profil utilisateur
_PAT_SALARIE = re.compile(r"\bsalari[eé]\b|\bemploy[eé]\b|\bcadre\b", re.I)
_PAT_ENTREPRENEUR = re.compile(
    r"entrepreneur|investisseur|investir|creer\s+(?:une\s+)?(?:societe|entreprise)|"
    r"creation\s+d['']entreprise",
    re.I,
)
_PAT_ETUDIANT = re.compile(r"\betudiant\b|\b[eé]tudiant\b", re.I)
_PAT_RETRAITE = re.compile(r"\bretraite\b|\bretraite\b", re.I)
_PAT_PARTICULIER = re.compile(r"\bparticulier\b", re.I)
_PAT_SOCIETE_PROFIL = re.compile(r"\bsociete\b|\bentreprise\b|\bsa\b|\bsarl\b", re.I)

# Entité / forme d'entreprise → fiscalité des affaires (pas personne physique)
_PAT_BUSINESS_ENTITY = re.compile(
    r"\bpme\b|\bstartup\b|\bsarl\b|\bsuarl\b|\bsua?rl\b|"
    r"\bsoci[eé]t[eé](?:s)?\b|\bentreprises?\b|\bentrepreneur(?:s|e|es)?\b|"
    r"\bnouvellement\s+cr[eé][eé]e?s?\b|"
    r"cr[eé]ation\s+d[''](?:une\s+)?(?:entreprise|soci[eé]t[eé])|"
    r"\bsa\b(?![a-z])",
    re.I,
)

# Objet de la demande
_PAT_FISCAL = re.compile(
    r"\bfisc(?:al|aux|ales|alit[eé])\b|avantages?\s+fiscaux?|mesures?\s+fiscales?|r[eé]gime\s+fiscal", re.I,
)
_PAT_AVANTAGES_GENERIC = re.compile(
    r"\bavantages?\b|\bdroits?\b|\bprivil[eé]ges?\b|\bincitations?\b|\bexon[eé]rations?\b", re.I,
)
_PAT_INVESTISSEMENT = re.compile(
    r"\binvestir\b|\binvestissement\b|\binvestisseur(?:s)?\b|\bprojet\s+d['']investissement\b|"
    r"primes?\s+d['']investissement|primes?\s+de\s+developpement",
    re.I,
)
_PAT_CHANGE = re.compile(
    r"\bchanges?\b|code\s+des?\s+changes?|devises?|transfert\s+de\s+fonds|domiciliation|"
    r"compte\s+(?:en\s+)?devises?|rapatriement|rapatrier|b[eé]n[eé]fices?",
    re.I,
)
_PAT_TVA = re.compile(r"\btva\b|taxe\s+sur\s+la\s+valeur\s+ajoutee", re.I)
_PAT_EXONERATION = re.compile(r"exon[eé]ration|exemption|exon[eé]r[eé]", re.I)
_PAT_DOUANE = re.compile(r"douane|droits?\s+de\s+douane|\bddc\b|\bddl\b", re.I)
_PAT_REVENU = re.compile(r"impot\s+sur\s+(?:le\s+)?revenu|\bir\b|revenu\s+salarial", re.I)
_PAT_IS = re.compile(r"impot\s+sur\s+(?:les\s+)?societes?|\bis\b", re.I)

# Faits explicitement exprimés (clarification — jamais de déduction incertaine)
_PAT_IMPORT_ACTIVITY = re.compile(
    r"\bimporter\b|\bimport(?:ation|ateur)\b|"
    r"je\s+(?:vais|souhaite|compte|veux)\s+importer|"
    r"importation\s+de\b",
    re.I,
)
_PAT_EQUIPEMENT = re.compile(
    r"equipements?|biens?\s+d['']?equipement|"
    r"materiel\s+(?:d['']?investissement|industriel|de\s+production)",
    re.I,
)
_PAT_INFORMATIQUE = re.compile(r"materiel\s+informatique|informatique", re.I)
_PAT_VEHICULE = re.compile(r"\bvehicule|voiture|automobile", re.I)
_PAT_PROJET_INVEST = re.compile(
    r"projet\s+d['']?investissement|"
    r"destine[e]?s?\s+(?:a|au|aux)\s+(?:un\s+)?projet|"
    r"pour\s+(?:un\s+)?projet\s+d['']?investissement|"
    r"dans\s+le\s+cadre\s+d['']?un\s+(?:projet\s+d['']?)?investissement|"
    r"afin\s+d['']?(?:investir|un\s+investissement)",
    re.I,
)
_PAT_INVESTISSEUR_EXPLICIT = re.compile(
    r"\binvestisseur\b|"
    r"en\s+tant\s+qu['']investisseur|"
    r"je\s+suis\s+(?:un[e]?\s+)?investisseur|"
    r"je\s+possede\s+(?:un\s+)?(?:statut\s+d['']?)?investisseur",
    re.I,
)
_PAT_CREATION_ENTREPRISE = re.compile(
    r"(?:je|qui)\s+(?:vais|souhaite|compte|veux|cr[eé]e)?\s*cr[eé]er?|"
    r"afin\s+de\s+cr[eé]er|"
    r"cr[eé]er?\s+(?:une\s+)?(?:societe|entreprise)|"
    r"cr[eé]e\s+(?:une\s+)?(?:societe|entreprise)|"
    r"creation\s+d['']?(?:une\s+)?(?:entreprise|societe)|"
    r"je\s+cree(?:r)?\s+(?:une\s+)?(?:societe|entreprise)|"
    r"nouvellement\s+cr[eé][eé]e?|"
    r"nouvelle(?:ment)?\s+(?:entreprise|societe|pme)|"
    r"pme\s+nouvellement",
    re.I,
)
_PAT_EXPORTATRICE = re.compile(
    r"totalement\s+exportatric|"
    r"entreprise\s+totalement\s+exportatric|"
    r"activite\s+totalement\s+exportatric|"
    r"societe\s+totalement\s+exportatric",
    re.I,
)
_PAT_COMPTE_DEVISES = re.compile(
    r"compte\s+(?:en\s+)?devises?|"
    r"(?:je\s+)?(?:vais|souhaite|compte|veux)\s+ouvrir\s+un\s+compte|"
    r"ouvrir\s+un\s+compte\s+(?:en\s+)?devises?",
    re.I,
)

# Secteur
_PAT_SECTEUR: Dict[str, re.Pattern] = {
    "industrie": re.compile(r"industri", re.I),
    "agriculture": re.compile(r"agricol|peche\b|elevage\b", re.I),
    "tic": re.compile(r"\btic\b|technolog|informatique|numerique|software|startup\s+tech", re.I),
    "tourisme": re.compile(r"tourisme|hotel\b|hebergement|resort", re.I),
    "energie": re.compile(
        r"energie|renouvelable|solaire|eolien|photovoltai|panneau\s+(?:solaire|pv)|"
        r"\bpv\b|\bcsp\b|centrale\s+(?:solaire|electrique)|eolienne|biomasse",
        re.I,
    ),
    "services": re.compile(r"\bservices?\b", re.I),
}

# Localisation — ZDR explicite
_PAT_ZDR = re.compile(
    r"\bzdr\b|zone\s+de\s+developpement\s+regional|hors\s+zdr", re.I,
)

# Gouvernorats / villes tunisiennes nommées → question géographiquement précise
_PAT_GOUVERNORAT = re.compile(
    r"\b(?:tunis|sfax|sousse|mon[ae]stir|nabeul|bizerte|gab[eè]s|gafsa|tozeur|"
    r"kibili|kebili|tataouine|medenine|m[eé]d[eé]nine|kasserine|sidi\s*bouzid|"
    r"siliana|jendouba|b[eé]ja|zaghouan|ariana|ben\s*arous|manouba|mahdia|kairouan|"
    r"kairouane|hammamet|djerba|jerba|zarzis|gabes)\b",
    re.I,
)

# Type d'exonération
_PAT_TYPE_EXON: Dict[str, re.Pattern] = {
    "tva": _PAT_TVA,
    "is": _PAT_IS,
    "douane": _PAT_DOUANE,
    "enregistrement": re.compile(r"droits?\s+d\s*enregistrement", re.I),
}

# Combinaison précise secteur + localisation
_PAT_SECTOR_PLUS_LOC = re.compile(
    r"(?:industri|agricol|tourisme|energie|renouvelable|\btic\b|service)"
    r".{0,60}"
    r"(?:zdr|zone\s+de\s+developpement|hors\s+zdr|gouvernorat|region)",
    re.I | re.S,
)

# Exonération précise (type d'impôt nommé)
_PAT_PRECISE_TAX = re.compile(
    r"(?:exoneration|exonere|exempte?)\s+(?:de\s+)?(?:la\s+)?"
    r"(?:tva|impot\s+sur\s+(?:les\s+)?societes?|droits?\s+de\s+douane|"
    r"droits?\s+d\s*enregistrement|contribution\s+sociale)",
    re.I,
)

# Termes vagues généraux
_PAT_VAGUE = re.compile(
    r"(?:quels?\s+)?(?:sont\s+)?(?:mes\s+|les\s+)?avantages?\s*\??\s*$|"
    r"que\s+prevoit\s+la\s+loi\s*\??|"
    r"puis-?je\s+beneficier\s+d\s*['']?\s*aides?\s*\??|"
    r"quelles?\s+aides?\s*\??|"
    r"quels?\s+droits?\s*\??",
    re.I,
)


# ---------------------------------------------------------------------------
# Banque de questions de clarification
# ---------------------------------------------------------------------------

_TOPIC_LABELS: Dict[str, str] = {
    "fiscal": "Avantages fiscaux",
    "business_fiscal": "Fiscalité des entreprises / PME",
    "investissement": "Primes d'investissement",
    "tva": "TVA",
    "douane": "Droits de douane",
    "change": "Code des changes",
    "revenu": "Fiscalité des revenus",
    "exoneration": "Exonération",
    "importation": "Importation",
    "compte_devises": "Compte en devises",
    "avantages": "Avantages juridiques",
    "prime": "Primes d'investissement",
}

_CLARIFICATION_QUESTIONS: Dict[str, ClarificationQuestion] = {
    "legal_topic_focus": ClarificationQuestion(
        field_id="legal_topic_focus",
        prompt=(
            "Votre question porte sur plusieurs sujets juridiques. "
            "Lequel souhaitez-vous traiter en priorité ?"
        ),
        options=list(_TOPIC_LABELS.values()),
    ),
    "objet_demande": ClarificationQuestion(
        field_id="objet_demande",
        prompt="Que souhaitez-vous connaître ?",
        options=[
            "Avantages fiscaux",
            "Primes d'investissement",
            "TVA",
            "Droits de douane",
            "Code des changes",
            "Fiscalité des revenus",
            "Autre",
        ],
    ),
    "profil_utilisateur": ClarificationQuestion(
        field_id="profil_utilisateur",
        prompt="Pouvez-vous préciser votre profil ?",
        options=[
            "Particulier",
            "Salarié",
            "Entrepreneur / Investisseur",
            "Société",
            "Étudiant",
            "Retraité",
            "Autre",
        ],
    ),
    "statut_residence": ClarificationQuestion(
        field_id="statut_residence",
        prompt="Vous êtes :",
        options=[
            "Résident en Tunisie",
            "Tunisien Résidant à l'Étranger (TRE)",
            "Non-résident",
        ],
    ),
    "secteur_investissement": ClarificationQuestion(
        field_id="secteur_investissement",
        prompt="Dans quel secteur souhaitez-vous investir ?",
        options=["Industrie", "Agriculture", "TIC", "Tourisme", "Services", "Énergie", "Autre"],
    ),
    "localisation": ClarificationQuestion(
        field_id="localisation",
        prompt="Le projet est-il dans une zone de développement régional ?",
        options=["Oui (ZDR)", "Non (Hors ZDR)", "Je ne sais pas"],
    ),
    "type_exoneration": ClarificationQuestion(
        field_id="type_exoneration",
        prompt="De quelle exonération s'agit-il ?",
        options=[
            "TVA",
            "Impôt sur les sociétés (IS)",
            "Droits de douane",
            "Droits d'enregistrement",
            "Je ne sais pas",
        ],
    ),
    "type_investissement": ClarificationQuestion(
        field_id="type_investissement",
        prompt="Quel type d'investissement ?",
        options=["Création de société", "Extension", "Projet exportateur", "Startup / PME", "PPP", "Autre"],
    ),
    "type_societe": ClarificationQuestion(
        field_id="type_societe",
        prompt="Votre société est :",
        options=["Tunisienne résidente", "Totalement exportatrice", "Partiellement exportatrice", "Étrangère"],
    ),
    "situation_economique": ClarificationQuestion(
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
    ),
    "cadre_juridique": ClarificationQuestion(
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
    ),
    "cadre_juridique_choix": ClarificationQuestion(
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
    ),
    "revenus_etrangers": ClarificationQuestion(
        field_id="revenus_etrangers",
        prompt="Percevez-vous des revenus de source étrangère ?",
        options=["Oui", "Non", "Je ne sais pas"],
    ),
    "fiscalite_salarie": ClarificationQuestion(
        field_id="fiscalite_salarie",
        prompt="Votre question porte-t-elle sur la fiscalité de vos revenus salariaux ?",
        options=["Oui", "Non — autre aspect", "Je ne sais pas"],
    ),
    "nature_etudes": ClarificationQuestion(
        field_id="nature_etudes",
        prompt="Quelle est la nature de vos études ou de votre formation ?",
        options=[
            "Études universitaires en Tunisie",
            "Formation professionnelle",
            "Études à l'étranger financées depuis la Tunisie",
            "Autre",
        ],
    ),
    "paiement_devises": ClarificationQuestion(
        field_id="paiement_devises",
        prompt="Les frais d'études sont-ils payés en devises ?",
        options=["Oui", "Non", "Je ne sais pas"],
    ),
    "transfert_objectif": ClarificationQuestion(
        field_id="transfert_objectif",
        prompt="Quel est votre objectif ?",
        options=[
            "Transférer des fonds",
            "Recevoir des fonds",
            "Compte en devises",
            "Rapatrier des revenus",
            "Autre",
        ],
    ),
    "exchange_compte_devises": ClarificationQuestion(
        field_id="exchange_compte_devises",
        prompt="Disposez-vous ou souhaitez-vous ouvrir un compte en devises ?",
        options=["Oui — j'en dispose déjà", "Oui — je souhaite en ouvrir un", "Non", "Je ne sais pas"],
    ),
    "exchange_rapatriement": ClarificationQuestion(
        field_id="exchange_rapatriement",
        prompt="S'agit-il d'un rapatriement de revenus ou de fonds vers la Tunisie ?",
        options=["Oui — rapatriement de revenus", "Oui — rapatriement d'autres fonds", "Non", "Je ne sais pas"],
    ),
    "exchange_autorisation": ClarificationQuestion(
        field_id="exchange_autorisation",
        prompt="L'opération nécessite-t-elle une autorisation de change ?",
        options=["Oui", "Non", "Je ne sais pas"],
    ),
    "project_type": ClarificationQuestion(
        field_id="project_type",
        prompt="Quel est le type de votre projet ?",
        options=["PME", "Startup", "Export", "Industrie", "Agriculture", "Tourisme", "Autre"],
    ),
    "regional_development_zone": ClarificationQuestion(
        field_id="regional_development_zone",
        prompt="Le projet est-il implanté dans une zone de développement régional (ZDR) ?",
        options=["Oui", "Non", "Je ne sais pas"],
    ),
}

# Normalisation des valeurs de l'objet_demande collectées via le CLI
_OBJET_NORMALIZE: Dict[str, str] = {
    "avantages fiscaux": "fiscal",
    "primes d'investissement": "investissement",
    "primes dinvestissement": "investissement",
    "investissement": "investissement",
    "tva": "tva",
    "droits de douane": "douane",
    "code des changes": "change",
    "changes": "change",
    "fiscalite des revenus": "revenu",
    "revenu": "revenu",
    "exoneration": "exoneration",
}


def _normalize_objet(raw: str) -> str:
    """Convertit la réponse brute de l'utilisateur en valeur canonique."""
    k = _n(raw)
    for key, val in _OBJET_NORMALIZE.items():
        if key in k:
            return val
    # Topic focus labels (CP3)
    for topic_id, label in _TOPIC_LABELS.items():
        if _n(label) == k or topic_id in k:
            return topic_id
    return k


def _detect_legal_topics(normalized_question: str) -> List[str]:
    """Collect all legal topics present in the ask (CP3 / I25).

    Additive detection — does not change primary objet_demande precedence.
    """
    n = normalized_question
    topics: List[str] = []
    has_compte = bool(
        _PAT_COMPTE_DEVISES.search(n) and re.search(r"compte|ouvrir", n)
    )
    if _PAT_TVA.search(n) and not _PAT_EXONERATION.search(n):
        topics.append("tva")
    if _PAT_EXONERATION.search(n):
        topics.append("exoneration")
    if has_compte:
        topics.append("compte_devises")
    if _PAT_IMPORT_ACTIVITY.search(n):
        topics.append("importation")
    if _PAT_INVESTISSEMENT.search(n):
        topics.append("investissement")
    # Generic change signals — preserve change/rapatriement alongside compte_devises
    if _PAT_CHANGE.search(n):
        if not has_compte or re.search(r"rapatriement|rapatrier|transfert|code\s+des?\s+changes?|devises?", n):
            topics.append("change")
    if _PAT_REVENU.search(n):
        topics.append("revenu")
    if _PAT_DOUANE.search(n) and "importation" not in topics:
        topics.append("douane")
    if _PAT_FISCAL.search(n):
        # Ne pas dualiser fiscal + business_fiscal (CP3)
        if _PAT_BUSINESS_ENTITY.search(n) or _PAT_CREATION_ENTREPRISE.search(n):
            topics.append("business_fiscal")
        else:
            topics.append("fiscal")
    if _PAT_CREATION_ENTREPRISE.search(n):
        topics.append("company")

    # Preserve order, drop duplicates
    seen: set = set()
    out: List[str] = []
    for topic in topics:
        if topic not in seen:
            seen.add(topic)
            out.append(topic)
    return out


_MULTI_TOPIC_CUE = re.compile(
    r"ainsi que|aussi bien|d['\u2019]une part|egalement|également|"
    r"respectivement|d['\u2019]autre part|\bet\b",
    re.I,
)


def _has_multi_topic_cue(normalized_question: str) -> bool:
    """True when the ask explicitly joins multiple legal topics.

    Year conjunctions like ``2025 et 2026`` are not multi-topic cues.
    """
    cleaned = re.sub(r"20\d{2}\s+et\s+20\d{2}", " ", normalized_question or "")
    return bool(_MULTI_TOPIC_CUE.search(cleaned))


def _resolve_legal_topics(
    normalized_question: str,
    *,
    objet_demande: Optional[str],
) -> List[str]:
    """Build legal_topics[] for READY policy."""
    detected = _detect_legal_topics(normalized_question)
    if not detected:
        return [objet_demande] if objet_demande else []
    return detected


def _parallel_topics_allowed(context: Dict[str, str]) -> bool:
    """Explicit parallel policy only — no silent parallel retrieval (I25)."""
    raw = context.get("__allow_parallel_topics__") or context.get(
        "expansion_policy_parallel_queries"
    )
    return str(raw or "").strip().lower() in {"1", "true", "yes", "oui"}


def _multi_topic_clarification_question(topics: List[str]) -> ClarificationQuestion:
    """Ask which unresolved legal topic to address (CP3)."""
    options = [_TOPIC_LABELS.get(t, t) for t in topics]
    base = _CLARIFICATION_QUESTIONS["legal_topic_focus"]
    return ClarificationQuestion(
        field_id=base.field_id,
        prompt=base.prompt,
        options=options or list(base.options),
    )


def _is_business_fiscal_context(normalized_question: str, state: KnowledgeState) -> bool:
    """True when fiscal ask targets a business entity (PME, société, …)."""
    if _PAT_BUSINESS_ENTITY.search(normalized_question):
        return True
    if state.creation_entreprise:
        return True
    if state.entreprise_exportatrice or state.type_societe:
        return True
    if state.profil_utilisateur in ("societe", "entrepreneur"):
        return True
    return False


# ---------------------------------------------------------------------------
# _build_state — extraction unifiée (question + contexte)
# ---------------------------------------------------------------------------

def _build_state(question: str, context: Dict[str, str]) -> KnowledgeState:
    """Construit KnowledgeState depuis la question brute ET le contexte collecté."""
    n = _n(question)
    state = KnowledgeState()

    # --- Précision directe ---
    state.has_legal_ref = bool(_PAT_LEGAL_REF.search(n))
    # Question géographiquement précise = nommée ville/gouvernorat (ortho exacte OU approx.)
    # + secteur technique connu → le pipeline investissement gère la géographie nativement.
    _has_city_investment = bool(
        _PAT_GOUVERNORAT.search(n)
        and (_PAT_INVESTISSEMENT.search(n) or _PAT_SECTEUR["energie"].search(n)
             or _PAT_SECTEUR["industrie"].search(n) or _PAT_SECTEUR["tourisme"].search(n))
    )
    # N'importe quel secteur précis + investissement → assez précis pour lancer le retrieval.
    # Le pipeline investissement gère lui-même le contexte géographique.
    _has_sector_investment = bool(
        _PAT_INVESTISSEMENT.search(n)
        and any(pat.search(n) for pat in _PAT_SECTEUR.values())
    )
    state.has_specific_entity = bool(
        _PAT_SPECIFIC_ENTITY.search(n)
        or _PAT_PRECISE_TAX.search(n)
        or _PAT_TECHNICAL_PRECISE.search(n)
        or _has_city_investment
        or _has_sector_investment
    )

    # --- Statut de résidence (question initiale) ---
    if _PAT_TRE.search(n):
        state.statut_residence = "TRE"
    elif _PAT_NON_RESIDENT.search(n):
        state.statut_residence = "non_resident"
    elif _PAT_RESIDENT.search(n):
        state.statut_residence = "resident"

    # --- Profil utilisateur (question initiale) ---
    if _PAT_SALARIE.search(n):
        state.profil_utilisateur = "salarie"
    elif _PAT_ENTREPRENEUR.search(n):
        state.profil_utilisateur = "entrepreneur"
    elif _PAT_ETUDIANT.search(n):
        state.profil_utilisateur = "etudiant"
    elif _PAT_RETRAITE.search(n):
        state.profil_utilisateur = "retraite"
    elif _PAT_PARTICULIER.search(n):
        state.profil_utilisateur = "particulier"
    elif _PAT_SOCIETE_PROFIL.search(n) or _PAT_BUSINESS_ENTITY.search(n):
        state.profil_utilisateur = "societe"
    elif state.statut_residence == "TRE":
        state.profil_utilisateur = "tre"

    # --- Objet de la demande (question initiale) ---
    # Import / compte devises avant investissement générique (évite de masquer l'objet réel)
    if _PAT_TVA.search(n) and not _PAT_EXONERATION.search(n):
        state.objet_demande = "tva"
    elif _PAT_EXONERATION.search(n):
        state.objet_demande = "exoneration"
    elif _PAT_COMPTE_DEVISES.search(n) and re.search(r"compte|ouvrir", n):
        state.objet_demande = "compte_devises"
    elif _PAT_IMPORT_ACTIVITY.search(n):
        state.objet_demande = "importation"
    elif _PAT_INVESTISSEMENT.search(n):
        state.objet_demande = "investissement"
    elif _PAT_CHANGE.search(n):
        state.objet_demande = "change"
    elif _PAT_REVENU.search(n):
        state.objet_demande = "revenu"
    elif _PAT_DOUANE.search(n):
        state.objet_demande = "douane"
    elif _PAT_FISCAL.search(n):
        # PME / société / création → fiscalité des affaires, pas personne physique
        if _is_business_fiscal_context(n, state):
            state.objet_demande = "business_fiscal"
        else:
            state.objet_demande = "fiscal"

    # --- Faits explicitement exprimés (jamais déduits de façon incertaine) ---
    if _PAT_IMPORT_ACTIVITY.search(n):
        state.import_activity = True
    if _PAT_EQUIPEMENT.search(n):
        state.type_bien = "biens_equipement"
    elif _PAT_INFORMATIQUE.search(n) and state.import_activity:
        state.type_bien = "informatique"
    elif _PAT_VEHICULE.search(n) and state.import_activity:
        state.type_bien = "vehicule"
    if _PAT_PROJET_INVEST.search(n):
        state.projet_investissement = True
    if _PAT_INVESTISSEUR_EXPLICIT.search(n):
        state.investisseur = True
        if state.profil_utilisateur is None:
            state.profil_utilisateur = "entrepreneur"
    if _PAT_CREATION_ENTREPRISE.search(n):
        state.creation_entreprise = True
        if state.objet_demande == "fiscal" and _is_business_fiscal_context(n, state):
            state.objet_demande = "business_fiscal"
    if _PAT_EXPORTATRICE.search(n):
        state.entreprise_exportatrice = True
        state.type_societe = "exportatrice"
        state.has_specific_entity = True

    # Reclassement défensif : fiscal + entité business → business_fiscal
    if state.objet_demande == "fiscal" and _is_business_fiscal_context(n, state):
        state.objet_demande = "business_fiscal"
    # --- Secteur (question initiale) ---
    for secteur_key, pat in _PAT_SECTEUR.items():
        if pat.search(n):
            state.secteur = secteur_key
            break

    # --- Localisation (question initiale) ---
    m = _PAT_ZDR.search(n)
    if m:
        state.localisation = "hors_zdr" if "hors" in m.group(0).lower() else "zdr"

    # --- Type d'exonération (question initiale) ---
    for exon_key, pat in _PAT_TYPE_EXON.items():
        if pat.search(n):
            state.type_exoneration = exon_key
            break

    # -----------------------------------------------------------------
    # Surcharge depuis le contexte collecté (prioritaire sur la question)
    # -----------------------------------------------------------------

    if context.get("statut_residence"):
        v = _n(context["statut_residence"])
        if "tre" in v or "etranger" in v:
            state.statut_residence = "TRE"
        elif "non" in v:
            state.statut_residence = "non_resident"
        else:
            state.statut_residence = "resident"

    if context.get("profil_utilisateur"):
        v = _n(context["profil_utilisateur"])
        if "salari" in v:
            state.profil_utilisateur = "salarie"
        elif "entrepreneur" in v or "investisseur" in v:
            state.profil_utilisateur = "entrepreneur"
        elif "etudiant" in v:
            state.profil_utilisateur = "etudiant"
        elif "retraite" in v:
            state.profil_utilisateur = "retraite"
        elif "societ" in v:
            state.profil_utilisateur = "societe"
        else:
            state.profil_utilisateur = v

    if context.get("objet_demande"):
        state.objet_demande = _normalize_objet(context["objet_demande"])

    if context.get("secteur_investissement"):
        v = _n(context["secteur_investissement"])
        for secteur_key, pat in _PAT_SECTEUR.items():
            if pat.search(v):
                state.secteur = secteur_key
                break
        else:
            state.secteur = v

    if context.get("localisation"):
        v = _n(context["localisation"])
        state.localisation = "hors_zdr" if "hors" in v or "non" in v else "zdr"

    if context.get("type_exoneration"):
        v = _n(context["type_exoneration"])
        if "tva" in v:
            state.type_exoneration = "tva"
        elif "is" in v or "societ" in v:
            state.type_exoneration = "is"
        elif "douane" in v:
            state.type_exoneration = "douane"
        elif "enregistrement" in v:
            state.type_exoneration = "enregistrement"
        else:
            state.type_exoneration = v

    if context.get("type_investissement"):
        state.type_investissement = _n(context["type_investissement"])

    if context.get("type_societe"):
        state.type_societe = _n(context["type_societe"])

    # --- legal_topics[] (CP3 / I25) ---
    # Focus answer collapses multi-topic asks to a single selected topic.
    focus_raw = context.get("legal_topic_focus") or context.get("focus_topic")
    if focus_raw:
        focus = _normalize_objet(str(focus_raw))
        state.objet_demande = focus
        state.legal_topics = [focus]
    else:
        state.legal_topics = _resolve_legal_topics(
            n, objet_demande=state.objet_demande
        )
        if state.objet_demande is None and state.legal_topics:
            state.objet_demande = state.legal_topics[0]

    return state


def _prefill_explicit_guidance_answers(
    question: str,
    context: Dict[str, str],
    state: KnowledgeState,
) -> Dict[str, str]:
    """Pré-remplit le contexte de guidage à partir des faits EXPLICITES uniquement.

    Ne pose jamais de confirmation sur une information déjà écrite dans la question.
    """
    out = dict(context or {})
    n = _n(question)

    def _set(field_id: str, value: str) -> None:
        if field_id not in out or not str(out.get(field_id) or "").strip():
            out[field_id] = value

    allowed_flows = _allowed_guidance_flows_for_objet(state.objet_demande)

    def _flow_allowed(flow_key: str) -> bool:
        return allowed_flows is None or flow_key in allowed_flows

    if state.import_activity and _flow_allowed("import"):
        if state.type_bien == "biens_equipement":
            _set("import_type_materiel", "Biens d'équipement")
        elif state.type_bien == "informatique":
            _set("import_type_materiel", "Matériel informatique")
        elif state.type_bien == "vehicule":
            _set("import_type_materiel", "Véhicule")
        if state.projet_investissement:
            _set("import_projet", "Oui")
        if state.investisseur:
            _set("import_investisseur", "Oui")

    if state.investisseur and _flow_allowed("import"):
        _set("import_investisseur", "Oui")
        if "profil_utilisateur" not in out:
            _set("profil_utilisateur", "Entrepreneur / Investisseur")

    if state.creation_entreprise:
        _set("export_entreprise", "Oui")
    if state.entreprise_exportatrice:
        _set("export_totale", "Oui")
        _set("export_activity", "Oui")

    if state.objet_demande == "business_fiscal" and _flow_allowed("vat"):
        # Guidage explicite : resolve_cadre_key → business_fiscal (avant personal_fiscal)
        _set("cadre_juridique_choix", "Fiscalité des entreprises et PME")
        if state.profil_utilisateur is None:
            _set("profil_utilisateur", "Société / PME")

    if (
        _flow_allowed("exchange")
        and (state.objet_demande == "compte_devises" or _PAT_COMPTE_DEVISES.search(n))
    ):
        _set("transfert_objectif", "Compte en devises")
        if re.search(r"ouvrir|ouvre|souhait|vais|compte\s+ouvrir", n):
            _set("exchange_compte_devises", "Oui — je souhaite en ouvrir un")
        else:
            _set("exchange_compte_devises", "Oui — j'en dispose déjà")

    if state.projet_investissement and not state.import_activity:
        _set("has_investment", "Oui")

    return out


_OBJET_TO_ALLOWED_GUIDANCE_FLOWS: Dict[str, frozenset[str]] = {
    "compte_devises": frozenset({"exchange"}),
    "change": frozenset({"exchange"}),
    "importation": frozenset({"import"}),
    "douane": frozenset({"import"}),
    "investissement": frozenset({"investment"}),
    "prime": frozenset({"investment"}),
    "fiscal": frozenset({"vat", "employment"}),
    "business_fiscal": frozenset({"vat", "employment"}),
    "avantages": frozenset({"vat", "employment"}),
    "tva": frozenset({"vat"}),
    "exoneration": frozenset({"vat"}),
    "revenu": frozenset({"employment"}),
}


def _allowed_guidance_flows_for_objet(objet_demande: Optional[str]) -> Optional[frozenset[str]]:
    if not objet_demande:
        return None
    return _OBJET_TO_ALLOWED_GUIDANCE_FLOWS.get(objet_demande)


# ---------------------------------------------------------------------------
# _can_answer — raisonnement : "puis-je répondre avec ce que je sais ?"
# ---------------------------------------------------------------------------

def _can_answer(state: KnowledgeState) -> bool:
    """True si le contexte est suffisant pour produire une réponse fiable."""

    # Court-circuit immédiat : référence légale ou entité spécifique précise
    if state.has_legal_ref or state.has_specific_entity:
        return True

    # Multi-sujets juridiques explicites → suffisant pour lancer RAG multi-agent
    if state.legal_topics and len(state.legal_topics) >= 2:
        return True

    # TRE + profil → suffisant dès que multi-domaine ou cadre TRE général
    if (state.statut_residence == "TRE" or state.profil_utilisateur == "tre"):
        return True

    # TRE + profil + objet investissement/primes → besoin secteur + localisation
    if (state.statut_residence == "TRE"
            and state.profil_utilisateur
            and state.objet_demande in ("investissement", "prime")
            and state.secteur and state.localisation):
        return True

    # Investissement sans TRE : secteur + localisation suffisent
    if (state.objet_demande == "investissement"
            and state.secteur and state.localisation):
        return True

    # Exonération + type précis → suffisant
    if state.objet_demande == "exoneration" and state.type_exoneration:
        return True

    # TVA mentionnée directement → suffisant (le retrieval se débrouille)
    if state.objet_demande == "tva":
        return True

    # Code des changes + statut de résidence → suffisant
    if state.objet_demande == "change" and state.statut_residence:
        return True

    # Revenus + profil (salarié TRE, etc.) → suffisant
    if state.objet_demande == "revenu" and state.profil_utilisateur:
        return True

    # Douane + type d'objet (le retrieval travaillera sur les articles douaniers)
    if state.objet_demande == "douane":
        return True

    # Importation avec type de bien déjà explicite + projet → suffisant pour lancer
    if (
        state.objet_demande == "importation"
        and state.type_bien
        and state.projet_investissement
        and state.investisseur
    ):
        return True

    # Compte en devises explicitement demandé → suffisant
    if state.objet_demande == "compte_devises":
        return True

    # Fiscal/avantages + profil (même sans résidence explicite) → suffisant
    # Le retrieval trouvera les textes adaptés au profil déclaré
    if state.objet_demande in ("fiscal", "business_fiscal", "avantages") and state.profil_utilisateur:
        return True

    # Multi-sujets juridiques explicites → suffisant pour lancer RAG multi-agent
    if state.legal_topics and len(state.legal_topics) >= 2:
        return True

    # Question vague sans aucune information → pas suffisant
    return False


# ---------------------------------------------------------------------------
# _most_informative_gap — choisit LE champ qui réduit le plus l'ambiguïté
# ---------------------------------------------------------------------------

def _most_informative_gap(state: KnowledgeState) -> str:
    """Retourne l'identifiant du champ le plus discriminant à demander.

    Logique : on part du plus général vers le plus spécifique.
    L'objet de la demande est toujours prioritaire : sans lui, on ne sait
    pas dans quelle direction chercher.

    INVARIANT : ne propose jamais un champ déjà connu dans le state.
    Un champ déjà renseigné (depuis la question ou le contexte) n'est
    JAMAIS redemandé, quelle que soit la branche empruntée.
    """
    # Snapshot des champs déjà renseignés (garde-fou défensif)
    known = {
        "statut_residence": state.statut_residence is not None,
        "profil_utilisateur": state.profil_utilisateur is not None,
        "objet_demande": state.objet_demande is not None,
        "secteur_investissement": state.secteur is not None,
        "localisation": state.localisation is not None,
        "type_investissement": state.type_investissement is not None,
        "type_exoneration": state.type_exoneration is not None,
        "type_societe": state.type_societe is not None,
    }

    def _ask(field: str) -> str:
        """Retourne le champ seulement s'il n'est pas déjà connu."""
        return "" if known.get(field) else field

    # 1. Sans objet, on ne sait pas de quoi on parle
    if not state.objet_demande:
        return "objet_demande"

    # 2. Investissement → secteur d'abord (le plus discriminant pour les primes/ZDR)
    if state.objet_demande in ("investissement", "prime"):
        if not state.secteur:
            return _ask("secteur_investissement")
        if not state.localisation:
            return _ask("localisation")
        # secteur + localisation ok → juste affiner le type si nécessaire
        if not state.type_investissement:
            return _ask("type_investissement")

    # 3. Fiscal/avantages → profil (salarié vs entrepreneur change tout)
    if state.objet_demande in ("fiscal", "business_fiscal", "avantages"):
        if not state.profil_utilisateur:
            return _ask("profil_utilisateur")
        # Ne demande statut_residence que s'il n'est vraiment pas connu
        if not state.statut_residence:
            return _ask("statut_residence")

    # 4. Exonération → type précis d'exonération
    if state.objet_demande == "exoneration":
        if not state.type_exoneration:
            return _ask("type_exoneration")

    # 5. Code des changes → statut de résidence
    if state.objet_demande == "change":
        if not state.statut_residence:
            return _ask("statut_residence")

    # 6. Revenus → profil
    if state.objet_demande == "revenu":
        if not state.profil_utilisateur:
            return _ask("profil_utilisateur")
        if not state.statut_residence:
            return _ask("statut_residence")

    # 7. Cas général : profil si inconnu
    if not state.profil_utilisateur:
        return _ask("profil_utilisateur")

    return ""  # rien à demander → on peut répondre


# ---------------------------------------------------------------------------
# Moteur principal
# ---------------------------------------------------------------------------

class LegalClarificationEngine:
    """Moteur de raisonnement adaptatif — aucun arbre fixe."""

    def analyze_question(
        self,
        question: str,
        context: Optional[Dict[str, str]] = None,
    ) -> LegalQuestionAnalysis:
        """Analyse la question + contexte et retourne READY ou NEED_CLARIFICATION."""
        context = dict(context or {})
        state = _build_state(question, context)
        # Extraction explicite → pré-remplir le contexte avant toute question
        context = _prefill_explicit_guidance_answers(question, context, state)
        state = _build_state(question, context)

        entities = self._state_to_entities(state)
        intent = self._state_to_intent(state)
        topic = state.statut_residence or state.objet_demande or ""
        allowed_guidance_flows = _allowed_guidance_flows_for_objet(state.objet_demande)
        if state.objet_demande == "business_fiscal":
            topics = [t for t in state.legal_topics if t != "fiscal"]
            if "business_fiscal" not in topics:
                topics.insert(0, "business_fiscal")
            state.legal_topics = topics
        elif state.objet_demande and state.objet_demande not in state.legal_topics:
            state.legal_topics = [state.objet_demande] + list(state.legal_topics)

        def _result(**kwargs: object) -> LegalQuestionAnalysis:
            """Attach KnowledgeState snapshot to every ClarificationResult (§4.1)."""
            kwargs.setdefault("knowledge_state", state)
            return LegalQuestionAnalysis(**kwargs)  # type: ignore[arg-type]

        # --- Comparaison A vs B (avant multi-topic) : ne pas forcer legal_topic_focus ---
        from knowledge.comparison_extraction import extract_dual_comparison_subjects

        dual_subjects = extract_dual_comparison_subjects(question)
        if dual_subjects is not None:
            state.comparison_mode = True
            state.comparison_kind = state.comparison_kind or "legal"
            state.comparison_entity_a = dual_subjects.subject_a
            state.comparison_entity_b = dual_subjects.subject_b
            # Preserve both concepts in legal_topics when already detected
            topics = list(state.legal_topics or [])
            if len(topics) < 2:
                # Fall back to textual subjects as topic markers (non-collapsing)
                for marker in (dual_subjects.subject_a, dual_subjects.subject_b):
                    if marker and marker not in topics:
                        topics.append(marker)
                state.legal_topics = topics
            cmp_entities = list(self._state_to_entities(state))
            if "comparison_mode" not in cmp_entities:
                cmp_entities.append("comparison_mode")
            cmp_entities.append(f"entity_a:{dual_subjects.subject_a}")
            cmp_entities.append(f"entity_b:{dual_subjects.subject_b}")
            enriched = self._build_enriched(question, context, state)
            return _result(
                question=question,
                status=READY_TO_SEARCH,
                intent="comparaison_juridique",
                topic="comparison",
                identified_entities=cmp_entities,
                missing_information=[],
                confidence=0.95,
                enriched_question=enriched,
            )

        # --- CP3 / I25: unresolved multi-topic blocks READY ---
        from investment_engine.retrieval_planner import _OBJET_TO_CADRE
        unique_cadres = {_OBJET_TO_CADRE.get(t, t) for t in (state.legal_topics or [])}
        explicit_multi_ask = bool(state.legal_topics and len(state.legal_topics) >= 2)
        if (
            len(unique_cadres) > 1
            and not (state.statut_residence == "TRE" or state.profil_utilisateur == "tre")
            and not explicit_multi_ask
            and not _parallel_topics_allowed(context)
            and not (context.get("legal_topic_focus") or context.get("focus_topic"))
        ):
            enriched = self._build_enriched(question, context, state)
            next_q = _multi_topic_clarification_question(list(state.legal_topics))
            return _result(
                question=question,
                status=NEED_CLARIFICATION,
                intent=intent,
                topic=topic,
                identified_entities=entities,
                missing_information=["legal_topic_focus"],
                confidence=0.55,
                next_question=next_q,
                enriched_question=enriched,
            )

        # --- Branche comparaison juridique année/article (avant tout guidage) ---
        from investment_engine.comparison_request import (
            build_comparison_enriched_query,
            detect_comparison_request,
        )

        comparison = detect_comparison_request(question)
        if comparison is not None and comparison.comparison_mode:
            # debug_paraphrase only — comparison primary_query is owned by Planner (§8.6)
            state.comparison_mode = True
            state.comparison_kind = state.comparison_kind or "legal"
            enriched = build_comparison_enriched_query(question, comparison)
            cmp_entities = list(entities)
            if "comparison_mode" not in cmp_entities:
                cmp_entities.append("comparison_mode")
            if comparison.years:
                cmp_entities.append("years:" + "-".join(str(y) for y in comparison.years))
            return _result(
                question=question,
                status=READY_TO_SEARCH,
                intent="comparaison_juridique",
                topic="comparison",
                identified_entities=cmp_entities,
                missing_information=[],
                confidence=0.95,
                enriched_question=enriched,
            )

        # --- Guidage LegalCase (prioritaire pour les autres flux) ---
        from investment_engine.agents.legal_guidance import (
            get_next_guidance_question,
            is_dossier_sufficient,
            procedure_specific_question,
            question_type_is_procedure,
        )

        # --- Branche procédurale : jamais de clarification générique ---
        # Une démarche est directement recherchable ; seule une question qui
        # sélectionne la procédure applicable (forme sociale, cadre de
        # l'opération) peut encore être posée.
        if question_type_is_procedure(question):
            proc_q = procedure_specific_question(question, context) or (
                get_next_guidance_question(
                    question, context, allowed_flow_keys=allowed_guidance_flows,
                )
            )
            enriched = self._build_enriched(question, context, state)
            if proc_q is None:
                return _result(
                    question=question,
                    status=READY_TO_SEARCH,
                    intent=intent,
                    topic=topic,
                    identified_entities=entities,
                    missing_information=[],
                    confidence=min(0.95, 0.65 + 0.05 * state.known_count),
                    enriched_question=enriched,
                )
            next_q = _CLARIFICATION_QUESTIONS.get(proc_q.field_id) or ClarificationQuestion(
                field_id=proc_q.field_id,
                prompt=proc_q.prompt,
                options=proc_q.options,
            )
            return _result(
                question=question,
                status=NEED_CLARIFICATION,
                intent=intent,
                topic=topic,
                identified_entities=entities,
                missing_information=[proc_q.field_id],
                confidence=0.60,
                next_question=next_q,
                enriched_question=enriched,
            )

        guidance_q = (
            None
            if (
                (
                    state.objet_demande == "exoneration"
                    and "tva" not in _n(question)
                    and not _n(question).startswith("exoneration tva")
                )
                or state.objet_demande in ("tva", "compte_devises", "change", "business_fiscal")
                or (state.legal_topics and len(state.legal_topics) >= 2)
                or (
                    (state.statut_residence == "TRE" or state.profil_utilisateur == "tre")
                    and state.objet_demande is not None
                )
                or (
                    "tous" in _n(str(context.get("cadre_juridique") or ""))
                    and "avantage" in _n(str(context.get("cadre_juridique") or ""))
                )
            )
            else get_next_guidance_question(
                question, context, allowed_flow_keys=allowed_guidance_flows,
            )
        )

        if state.has_legal_ref:
            enriched = self._build_enriched(question, context, state)
            return _result(
                question=question,
                status=READY_TO_SEARCH,
                intent=intent,
                topic=topic,
                identified_entities=entities,
                missing_information=[],
                confidence=min(0.95, 0.60 + 0.05 * state.known_count),
                enriched_question=enriched,
            )

        if is_dossier_sufficient(
            question, context, allowed_flow_keys=allowed_guidance_flows,
        ):
            enriched = self._build_enriched(question, context, state)
            return _result(
                question=question,
                status=READY_TO_SEARCH,
                intent=intent,
                topic=topic,
                identified_entities=entities,
                missing_information=[],
                confidence=min(0.92, 0.65 + 0.05 * state.known_count),
                enriched_question=enriched,
            )

        if guidance_q is not None:
            next_q = _CLARIFICATION_QUESTIONS.get(guidance_q.field_id) or ClarificationQuestion(
                field_id=guidance_q.field_id,
                prompt=guidance_q.prompt,
                options=guidance_q.options,
            )
            enriched = self._build_enriched(question, context, state)
            return _result(
                question=question,
                status=NEED_CLARIFICATION,
                intent=intent,
                topic=topic,
                identified_entities=entities,
                missing_information=[guidance_q.field_id],
                confidence=max(0.25, 0.65 - 0.05),
                next_question=next_q,
                enriched_question=enriched,
            )

        if _can_answer(state):
            enriched = self._build_enriched(question, context, state)
            return _result(
                question=question,
                status=READY_TO_SEARCH,
                intent=intent,
                topic=topic,
                identified_entities=entities,
                missing_information=[],
                confidence=min(0.95, 0.60 + 0.05 * state.known_count),
                enriched_question=enriched,
            )

        gap = _most_informative_gap(state)
        if not gap:
            # Rien à demander → on lance quand même (fail-safe)
            enriched = self._build_enriched(question, context, state)
            return _result(
                question=question,
                status=READY_TO_SEARCH,
                intent=intent,
                topic=topic,
                identified_entities=entities,
                missing_information=[],
                confidence=0.60,
                enriched_question=enriched,
            )

        next_q = _CLARIFICATION_QUESTIONS.get(gap)
        missing = [gap]
        confidence = max(0.20, 0.65 - 0.08 * len(missing))
        enriched = self._build_enriched(question, context, state)

        return _result(
            question=question,
            status=NEED_CLARIFICATION,
            intent=intent,
            topic=topic,
            identified_entities=entities,
            missing_information=missing,
            confidence=confidence,
            next_question=next_q,
            enriched_question=enriched,
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _state_to_entities(self, state: KnowledgeState) -> List[str]:
        entities = []
        if state.statut_residence:
            entities.append(state.statut_residence)
        if state.profil_utilisateur:
            entities.append(f"profil:{state.profil_utilisateur}")
        if state.objet_demande:
            entities.append(f"objet:{state.objet_demande}")
        if state.type_bien:
            entities.append(f"type_bien:{state.type_bien}")
        if state.projet_investissement:
            entities.append("projet_investissement")
        if state.investisseur:
            entities.append("investisseur")
        if state.creation_entreprise:
            entities.append("creation_entreprise")
        if state.entreprise_exportatrice:
            entities.append("entreprise_exportatrice")
        if state.import_activity:
            entities.append("importation")
        if state.secteur:
            entities.append(f"secteur:{state.secteur}")
        if state.localisation:
            entities.append(f"localisation:{state.localisation}")
        if state.type_exoneration:
            entities.append(f"exoneration:{state.type_exoneration}")
        if state.has_legal_ref:
            entities.append("legal_ref")
        if state.has_specific_entity:
            entities.append("specific_entity")
        if state.comparison_mode:
            entities.append("comparison_mode")
            if state.comparison_entity_a:
                entities.append(f"entity_a:{state.comparison_entity_a}")
            if state.comparison_entity_b:
                entities.append(f"entity_b:{state.comparison_entity_b}")
        return entities

    def _state_to_intent(self, state: KnowledgeState) -> str:
        if state.comparison_mode:
            return "comparaison_juridique"
        if state.statut_residence == "TRE":
            return "TRE"
        if state.objet_demande:
            return state.objet_demande
        return "general"

    def _build_enriched(
        self,
        question: str,
        context: Dict[str, str],
        state: KnowledgeState,
    ) -> str:
        """Construit une question juridique enrichie en langage naturel.

        La question finale doit :
        - Contenir tous les éléments connus (statut, profil, objet, secteur…)
        - Être formulée comme une question précise (pas une liste de labels)
        - Ne pas déclencher de second cycle de profilage dans harmonize.py
        """
        # Si aucun contexte supplémentaire → retourner telle quelle
        if not context:
            return question.strip()

        # PROCÉDURE : ne jamais réécrire en question d'avantages
        from investment_engine.response_intent import is_procedure_form_question

        if is_procedure_form_question(question):
            return question.strip()

        # Construire les attributs de l'utilisateur
        statut = state.statut_residence  # "TRE" | "resident" | "non_resident" | None
        profil = state.profil_utilisateur
        objet = state.objet_demande

        # Libellés lisibles pour chaque valeur normalisée
        statut_label: Dict[str, str] = {
            "TRE": "tunisien résidant à l'étranger",
            "resident": "résident en Tunisie",
            "non_resident": "non-résident",
        }
        profil_label: Dict[str, str] = {
            "salarie": "salarié",
            "entrepreneur": "entrepreneur / investisseur",
            "etudiant": "étudiant",
            "retraite": "retraité",
            "particulier": "particulier",
            "societe": "société",
        }
        objet_label: Dict[str, str] = {
            "fiscal": "avantages fiscaux",
            "avantages": "avantages",
            "investissement": "avantages et primes d'investissement",
            "prime": "primes d'investissement",
            "change": "réglementation du code des changes",
            "tva": "TVA applicable",
            "exoneration": "exonérations fiscales",
            "douane": "droits de douane",
            "revenu": "fiscalité des revenus",
        }

        # Construction naturelle selon ce qu'on sait
        who_parts: List[str] = []
        if statut:
            who_parts.append(statut_label.get(statut, statut))
        if profil:
            who_parts.append(profil_label.get(profil, profil))

        what = objet_label.get(objet or "", "") if objet else ""

        # Contexte investissement
        secteur_ctx = context.get("secteur_investissement", "")
        localisation_ctx = context.get("localisation", "")
        type_exon = context.get("type_exoneration", "")
        type_inv = context.get("type_investissement", "")

        # --- Formulation ---
        if who_parts and what:
            who = " ".join(who_parts)
            q = f"Quels sont les {what} applicables à un {who}"
            if secteur_ctx:
                q += f" dans le secteur {secteur_ctx.lower()}"
            if localisation_ctx and "zdr" in localisation_ctx.lower():
                q += " en zone de développement régional (ZDR)"
            elif localisation_ctx and "hors" in localisation_ctx.lower():
                q += " hors zone de développement régional"
            if type_inv:
                q += f" pour un projet de type {type_inv.lower()}"
            if type_exon:
                q += f" (exonération : {type_exon})"
            q += " selon les textes juridiques tunisiens ?"
            return q

        if who_parts and not what:
            who = " ".join(who_parts)
            if secteur_ctx:
                return (
                    f"Quels sont les avantages et obligations applicables à un {who} "
                    f"dans le secteur {secteur_ctx.lower()} selon les textes juridiques tunisiens ?"
                )
            return (
                f"Quels sont les avantages et obligations applicables à un {who} "
                f"selon les textes juridiques tunisiens ?"
            )

        if not who_parts and what:
            q = f"Quelle est la réglementation relative aux {what}"
            if secteur_ctx:
                q += f" dans le secteur {secteur_ctx.lower()}"
            if localisation_ctx:
                q += f" ({localisation_ctx})"
            q += " selon les textes juridiques tunisiens ?"
            return q

        # Fallback : question originale + contexte brut
        parts = [question.strip()]
        labels_fb = {
            "profil_utilisateur": "Profil",
            "statut_residence": "Statut",
            "objet_demande": "Objet",
            "secteur_investissement": "Secteur",
            "localisation": "Localisation",
            "type_exoneration": "Type d'exonération",
            "type_investissement": "Type d'investissement",
        }
        for key, value in context.items():
            if value and value not in ("__pending__", "placeholder"):
                label = labels_fb.get(key, key)
                parts.append(f"{label} : {value}")
        return ". ".join(parts)


# ---------------------------------------------------------------------------
# Singleton / point d'entrée public
# ---------------------------------------------------------------------------

_engine: Optional[LegalClarificationEngine] = None


def get_engine() -> LegalClarificationEngine:
    global _engine
    if _engine is None:
        _engine = LegalClarificationEngine()
    return _engine


def analyze_question(
    question: str,
    context: Optional[Dict[str, str]] = None,
) -> LegalQuestionAnalysis:
    """Point d'entrée — analyse adaptative, retourne READY_TO_SEARCH ou NEED_CLARIFICATION."""
    return get_engine().analyze_question(question, context)
