"""Taxonomie juridique unifiée — source unique pour l'indexation et le retrieval.

Toutes les collections (lois de finances, investissement, décrets, exchange)
utilisent les mêmes identifiants de tags et les mêmes champs de métadonnées.

Les tags historiques (ex. ``tunisiens_residents_etranger``) sont mappés via
``LEGACY_TAG_ALIASES`` pour la compatibilité avec les index existants.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Tuple

LegalDomain = str  # finance | investment | exchange

# Tags trop génériques — interdits en indexation (Phase 4).
BANNED_TAGS: FrozenSet[str] = frozenset({
    "investissement",
    "conditions",
    "organisme",
    "fonds",
    "fonds_speciaux",
    "exoneration_avantage_fiscal",
    "change",  # remplacé par ``exchange`` sauf fallback explicite
    "decret",
    "procedure",
    "controle",
    "commission",
    "creation",
    "modification",
    "abrogation",
    "eligibilite",
    "beneficiaire",
})

# (pattern, unified_tag) — ordre : patterns les plus spécifiques en premier.
UNIFIED_TAG_PATTERNS: Tuple[Tuple[str, str], ...] = (
    # --- Bénéficiaires / statuts ---
    (
        r"r[ée]sident.{0,20}[ée]tranger|tunisien.{0,15}r[ée]sid.{0,15}[ée]tranger|"
        r"tunisien.{0,15}non.r[ée]sid|\bdiaspora\b|expatrie(?:e|s)?|retour\s+d[ée]finitif|\btre\b",
        "tre",
    ),
    (r"\bnon[- ]r[ée]sid(?:ent|ant|e)?(?:s)?\b", "non_resident"),
    (r"\br[ée]sid(?:ent|ant|e)?(?:s)?\s+(?:en\s+)?tunisie\b|\bhabitant(?:e)?s?\s+(?:en\s+)?tunisie\b", "resident"),
    (r"\bsalari[eé](?:s)?\b|\bemploy[eé](?:s)?\b|\btravailleur(?:s)?\s+salar", "employee"),
    (r"\bretrait[eé](?:s)?\b|\bpension(?:s)?\b", "retiree"),
    (r"\betudiant(?:e)?s?\b|\b[ée]tudiant(?:e)?s?\b", "student"),
    (r"\bexportateur(?:s)?\b|\bentreprise\s+totalement\s+exportatric", "exporter"),
    (r"\bimportateur(?:s)?\b|\bimport(?:ation|ateur)\b", "importer"),
    (r"\bagriculteur(?:s)?\b|\bexploitation\s+agricole\b", "farmer"),
    (r"\bhandicap[eé]?e?s?\b|\bpersonnes?\s+handicap", "disability"),
    # --- Entités / taille ---
    (r"\bpetites\s+et\s+moyennes\s+entreprises|\bPME\b", "pme"),
    (r"\bstartup(?:s)?\b|\bstart-up\b|\bjeune\s+entreprise\b", "startup"),
    (r"\bpersonne\s+physique\b", "natural_person"),
    (r"\bpersonne\s+morale\b|\bsoci[ée]t[ée]\b|\bSARL\b|\bSA\b", "legal_entity"),
    (r"\bassociation(?:s)?\b|\borganisme\s+non\s+gouvernemental\b|\bONG\b", "association"),
    (r"\binvestisseur(?:s)?\s+[ée]tranger(?:s)?\b|\bcapitaux\s+[ée]tranger(?:s)?\b", "foreign_investor"),
    # --- Secteurs ---
    (r"\btourisme\b|\bh[ôo]tellerie\b|\bhotellerie\b|\bactivit[ée]s?\s+touristiques\b", "tourism"),
    (r"\bagricol(?:e|ure)\b|\bsecteur\s+agricole\b|\bp[êe]che\b|\b[ée]levage\b", "agriculture"),
    (r"\bindustr(?:ie|iel(?:le)?s?)\b|\bmanufactur", "industry"),
    (r"\bsant[ée]\b|\bm[ée]dicament\b|\bh[ôo]pital\b", "health"),
    (r"\bphotovolta[ïi]que\b|\bpanneau(?:x)?\s+solaire\b|\b[ée]nergie\s+solaire\b", "photovoltaic"),
    (r"\b[ée]nerg(?:ie|ies)\s+renouvelables?\b|\b[ée]olien\b|\brenouvelable\b", "energy"),
    (r"\bnum[ée]rique\b|\bTIC\b|\binformatique\b|\btechnolog", "digital"),
    (r"\btransport\b|\blogistique\b", "transport"),
    (r"\b[ée]ducation\b|\benseignement\b|\buniversit[ée]\b", "education"),
    # --- Fiscal / taxes ---
    (r"\btaxe\s+sur\s+la\s+valeur\s+ajout[ée]e|\bTVA\b", "vat"),
    (r"\bimp[ôo]t\s+sur\s+le\s+revenu|\bIRPP\b", "income_tax"),
    (r"\bimp[ôo]t\s+sur\s+les\s+soci[ée]t[ée]s|\bIS\b", "corporate_tax"),
    (r"\bdroits?\s+de\s+douane|\bimportation\b|\bdouan(?:e|ier)\b", "customs"),
    (r"\bfortune\b|\bpatrimoine\b", "wealth_tax"),
    # --- Avantages (précis) ---
    (r"\bexon[ée]ration(?:s)?\b|\bsuspension\s+de\s+la\s+taxe\b", "exoneration"),
    (r"\babattement(?:s)?\b|\br[ée]duction(?:s)?\s+(?:de\s+)?(?:taxe|imp[ôo]t)\b", "reduction"),
    (r"\bcr[ée]dit\s+d['']imp[ôo]t\b|\bd[ée]duction\s+fiscale\b", "tax_credit"),
    (r"\bfranchise(?:s)?\s+(?:douani[èe]re|totale|partielle)\b|\bfranchise\s+douani", "franchise"),
    (r"\bprime(?:s)?\s+d['']investissement\b|\bprime(?:s)?\s+de\s+d[ée]veloppement\b", "investment_prime"),
    (r"\bsubvention(?:s)?\b|\baide(?:s)?\s+financi[èe]re(?:s)?\b", "subsidy"),
    (r"\bavantages?\s+fiscaux\b|\bincitations?\s+fiscales\b", "tax_incentive"),
    # --- Investissement (précis, pas générique) ---
    (r"\bloi\s+(?:de\s+l'?|d')?investissement\b|\bloi\s+n[°o]?\s*2016[-\s]?71\b", "investment_law"),
    (r"\bzone(?:s)?\s+de\s+d[ée]veloppement\s+r[ée]gional\b|\bZDR\b", "regional_development"),
    (r"\bAPII\b|\bAgence\s+de\s+[Pp]romotion\s+de\s+l'?[Ii]nvestissement\b", "apii"),
    (r"\bdessalement\b|\bd[ée]salinisation\b|\bstation(?:s)?\s+de\s+dessalement\b", "water_desalination"),
    (r"\bressources?\s+(?:en\s+)?eau\b|\beau\s+potable\b|\bhydrique\b", "water_resources"),
    # --- Change / devises ---
    (r"\bcode\s+des?\s+changes?\b|\bcontr[ôo]le\s+des?\s+changes?\b", "exchange_code"),
    (r"\bchange(?:s)?\b|\bcommerce\s+ext[ée]rieur\b|\bdevise(?:s)?\b", "exchange"),
    (r"\btransfert(?:s)?\s+(?:de\s+)?devise(?:s)?\b|\btransfert\b", "transfer"),
    (r"\bcompte\s+(?:en\s+)?devise(?:s)?\b", "foreign_currency_account"),
    (r"\bcompte\s+convertible\b", "convertible_account"),
    (r"\binterm[ée]diaire\s+agr[ée][ée]\b", "authorized_intermediary"),
    (r"\bBCT\b|\bbanque\s+centrale\b", "bct"),
    (r"\bbanque(?:s)?\b|\bfinancement\s+bancaire\b|\bcr[ée]dit\b", "bank"),
    (r"\bexportation(?:s)?\b|\bexport\b", "export"),
    (r"\bimportation(?:s)?\b|\bimport\b", "import"),
    (r"\bcession\s+(?:de\s+)?devise(?:s)?\b", "currency_transfer"),
    (r"\bcr[ée]dit\s+documentaire\b", "documentary_credit"),
    (r"\bdomiciliation\s+bancaire\b", "bank_domiciliation"),
    (r"\ballocation\s+touristique\b", "tourist_allowance"),
    (r"\b[ée]tudes?\s+[àa]\s+l['']etranger\b", "study_abroad"),
    (r"\bfrais\s+m[ée]dicaux\b", "medical_expenses"),
    (r"\bautorisation\b|\bautoris[ée]\b", "authorization"),
    (r"\bd[ée]claration\b", "declaration"),
    (r"\bsanction(?:s)?\b|\bp[ée]nalit[ée](?:s)?\b|\bamende(?:s)?\b", "penalties"),
    (r"\br[èe]glement\b|\br[èe]glementation\b", "regulation"),
    # --- Sociétés commerciales ---
    (r"\bcode\s+des\s+soci[ée]t[ée]s(?:\s+commerciales)?\b", "company_code"),
    (r"\bS\.?\s*A\.?\s*R\.?\s*L\.?\b|\bsoci[ée]t[ée]\s+[àa]\s+responsabilit[ée]\s+limit[ée]e\b", "sarl"),
    (r"\bS\.?\s*U\.?\s*A\.?\s*R\.?\s*L\.?\b|\bsoci[ée]t[ée]\s+unipersonnelle\b", "suarl"),
    (r"\bsoci[ée]t[ée]\s+anonyme\b", "sa"),
    (r"\bS\.?\s*N\.?\s*C\.?\b|\bsoci[ée]t[ée]\s+en\s+nom\s+collectif\b", "snc"),
    (r"\bconstitution\b|\bconstitu[ée]e?\b|\bactes?\s+constitutif\b", "constitution"),
    (r"\bimmatriculation\b|\bregistre\s+(?:du\s+|de\s+)?commerce\b", "company_registration"),
    (r"\bassembl[ée]e\s+g[ée]n[ée]rale\b", "general_meeting"),
    (r"\bg[ée]rant(?:e)?s?\b|\bg[ée]rance\b", "management"),
    (r"\bcommissaire(?:s)?\s+aux\s+comptes\b", "auditor"),
    (r"\bfusion\b|\bscission\b", "merger"),
    (r"\bliquidation\b|\bdissolution\b", "liquidation"),
    (r"\bcapital\s+social\b|\baugmentation\s+(?:du\s+)?capital\b", "share_capital"),
    # --- Autres ---
    (r"\bv[ée]hicule(?:s)?\b|\bvoiture(?:s)?\b|\bautomobile(?:s)?\b|\bmotocycle\b", "vehicle"),
    (r"\blogement\b|\bhabitat\b|\blogement\s+social\b", "housing"),
    (r"\bemploi\b|\bch[ôo]meur\b|\brecrutement\b", "employment"),
    (r"\b[ée]nerg(?:ie|ies)\b", "energy"),
)

# Anciens tags → nouveaux (compatibilité retrieval sur index non réindexés).
LEGACY_TAG_ALIASES: Dict[str, str] = {
    "tunisiens_residents_etranger": "tre",
    "vehicules_automobiles": "vehicle",
    "pme_startups": "pme",
    "agriculture_peche": "agriculture",
    "personnes_handicapees": "disability",
    "tva": "vat",
    "douane_importation": "customs",
    "impot_revenu": "income_tax",
    "impot_societes": "corporate_tax",
    "exoneration_avantage_fiscal": "exoneration",
    "regularisation_penalites": "penalties",
    "fonds_speciaux": "special_fund",
    "retraite_pension": "retiree",
    "sante": "health",
    "logement": "housing",
    "environnement_energie": "energy",
    "financement_bancaire": "bank",
    "impot_fortune": "wealth_tax",
    "emploi": "employment",
    "loi_investissement": "investment_law",
    "investissement_etranger": "foreign_investor",
    "code_changes_devises": "exchange_code",
    "dessalement": "water_desalination",
    "eau_ressources": "water_resources",
    "primes_aides": "subsidy",
    "investissement": "investment_law",
    "incitations": "tax_incentive",
    "prime": "investment_prime",
    "subvention": "subsidy",
    "financement": "bank",
    "autorisation": "authorization",
    "agriculture": "agriculture",
    "industrie": "industry",
    "tourisme": "tourism",
    "energie": "energy",
    "exportation": "export",
    "exportateur": "exporter",
    "importation": "import",
    "change": "exchange",
    "devise": "exchange",
    "banque": "bank",
    "bct": "bct",
    "intermediaire_agree": "authorized_intermediary",
    "transfert": "transfer",
    "compte_devises": "foreign_currency_account",
    "compte_convertible": "convertible_account",
    "commerce_exterieur": "exchange",
    "cession": "currency_transfer",
    "resident": "resident",
    "non_resident": "non_resident",
    "avantages_fiscaux": "tax_incentive",
    "avantages_financiers": "subsidy",
}

# Inverse : nouveau tag → anciens équivalents (filtre Qdrant multi-valeurs).
UNIFIED_TO_LEGACY: Dict[str, List[str]] = {}
for _legacy, _unified in LEGACY_TAG_ALIASES.items():
    UNIFIED_TO_LEGACY.setdefault(_unified, []).append(_legacy)

TAG_EXPANSIONS: Dict[str, str] = {
    "tre": "tunisien résident à l'étranger TRE non-résident statut fiscal",
    "vehicle": "importation véhicule automobile franchise douanière",
    "pme": "petites et moyennes entreprises régime fiscal incitatif",
    "startup": "startup jeune entreprise label incitations",
    "agriculture": "secteur agricole pêche élevage exonérations",
    "disability": "personnes handicapées avantages fiscaux sociaux",
    "vat": "taxe sur la valeur ajoutée TVA taux réduit exonération",
    "customs": "droits de douane importation régime douanier",
    "income_tax": "impôt sur le revenu IRPP barème personnes physiques",
    "corporate_tax": "impôt sur les sociétés IS entreprises",
    "exoneration": "exonération fiscale abattement suspension taxe",
    "penalties": "amendes pénalités fiscales régularisation contentieux",
    "retiree": "retraite pension fiscalité retraités",
    "health": "santé médicaments hôpitaux exonérations",
    "housing": "logement habitat social avantages fiscaux",
    "energy": "énergies renouvelables environnement incitations",
    "photovoltaic": "photovoltaïque panneaux solaires énergie solaire",
    "bank": "financement bancaire crédit incitations",
    "wealth_tax": "impôt fortune patrimoine",
    "employment": "emploi recrutement incitations sociales",
    "investment_law": "loi investissement 2016-71 incitations primes",
    "foreign_investor": "investissement étranger capitaux étrangers",
    "exchange_code": "code des changes contrôle devises",
    "water_desalination": "dessalement eau de mer station",
    "water_resources": "ressources eau potable hydrique",
    "apii": "APII agence promotion investissement",
    "subsidy": "subventions aides financières primes",
    "investment_prime": "prime investissement développement régional",
    "exchange": "change devises transferts rapatriement",
    "transfer": "transfert devises rapatriement",
    "foreign_currency_account": "compte en devises ouverture",
    "exporter": "exportateur entreprise exportatrice incitations",
    "tourism": "tourisme hôtellerie activités touristiques",
    "tax_incentive": "avantages fiscaux incitations exonérations",
    "tax_credit": "crédit d'impôt déduction fiscale",
    "franchise": "franchise douanière totale partielle",
    "reduction": "réduction impôt abattement fiscal",
    "regional_development": "zone développement régional ZDR prime",
    "employee": "salarié employé régime fiscal travail",
    "student": "étudiant allocation études étranger",
    "farmer": "agriculteur exploitation agricole",
    "natural_person": "personne physique particulier",
    "legal_entity": "personne morale société entreprise",
    "foreign_investor": "investisseur étranger capitaux",
    "company_code": "code des sociétés commerciales constitution immatriculation",
    "sarl": "SARL société à responsabilité limitée",
    "suarl": "SUARL société unipersonnelle",
    "sa": "société anonyme SA actionnaires",
    "snc": "SNC société en nom collectif",
    "constitution": "constitution création société formalités",
    "company_registration": "immatriculation registre de commerce",
    "general_meeting": "assemblée générale ordinaire extraordinaire",
    "management": "gérant gérance administrateur",
    "auditor": "commissaire aux comptes",
    "merger": "fusion scission transformation",
    "liquidation": "liquidation dissolution clôture",
    "share_capital": "capital social augmentation réduction",
}

TAG_FUZZY_KEYWORDS: Dict[str, List[str]] = {
    "tre": ["tre", "expatrie", "diaspora"],
    "vehicle": ["vehicule", "voiture", "automobile"],
    "pme": ["pme"],
    "startup": ["startup"],
    "agriculture": ["agricole", "agriculteur", "peche"],
    "vat": ["tva"],
    "customs": ["douane", "douanier"],
    "income_tax": ["irpp", "revenu"],
    "corporate_tax": ["is", "societes"],
    "exoneration": ["exoneration", "abattement"],
    "penalties": ["amende", "penalite"],
    "retiree": ["retraite", "pension"],
    "health": ["sante", "hopital"],
    "housing": ["logement", "habitat"],
    "energy": ["energie", "renouvelable"],
    "photovoltaic": ["photovoltaique", "solaire"],
    "bank": ["banque", "credit"],
    "employment": ["emploi", "chomeur"],
    "investment_law": ["investissement", "loi"],
    "foreign_investor": ["investisseur", "capitaux"],
    "exchange_code": ["changes", "devises"],
    "subsidy": ["prime", "subvention", "aide"],
    "exchange": ["change", "devise"],
    "exporter": ["exportateur", "export"],
    "tourism": ["tourisme", "hotel"],
    "tax_incentive": ["avantages", "fiscaux"],
}

MAX_TAGS_PER_CHUNK = 8
MAX_TAGS_QUERY = 3
FUZZY_MIN_RATIO = 0.82

_WORD_RE = re.compile(r"[a-zà-ÿ0-9]+", re.IGNORECASE)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


def normalize_unified_tag(tag: str) -> str:
    """Normalise un identifiant de tag."""
    if tag in LEGACY_TAG_ALIASES:
        return LEGACY_TAG_ALIASES[tag]
    return tag.strip().lower().replace(" ", "_")


def extract_unified_tags(text: str, *, max_tags: int = MAX_TAGS_PER_CHUNK) -> List[str]:
    """Extrait les tags unifiés depuis un texte (chunk ou article)."""
    if not (text or "").strip():
        return []
    found: List[str] = []
    seen: set = set()
    for pattern, tag in UNIFIED_TAG_PATTERNS:
        if tag in BANNED_TAGS:
            continue
        if re.search(pattern, text, re.IGNORECASE):
            if tag not in seen:
                seen.add(tag)
                found.append(tag)
        if len(found) >= max_tags:
            break
    return sorted(found)


def extract_article_tags(theme: str, body: str) -> List[str]:
    """Tags agrégés au niveau article (référence / debug — pas utilisés au retrieval)."""
    combined = f"{theme or ''}\n{body or ''}".strip()
    return extract_unified_tags(combined, max_tags=MAX_TAGS_PER_CHUNK)


def extract_chunk_tags(chunk_text: str) -> List[str]:
    """Tags spécifiques au chunk — utilisés par le retrieval (champ ``tags``)."""
    return extract_unified_tags(chunk_text or "", max_tags=MAX_TAGS_PER_CHUNK)


def resolve_filter_tag_values(tag: str) -> List[str]:
    """Retourne le tag unifié + alias legacy pour filtres Qdrant (compatibilité index)."""
    unified = normalize_unified_tag(tag)
    values = [unified]
    values.extend(UNIFIED_TO_LEGACY.get(unified, []))
    if tag not in values and tag != unified:
        values.append(tag)
    return list(dict.fromkeys(values))


def _first_match(patterns: Sequence[Tuple[str, str]], text: str) -> Optional[str]:
    for pattern, label in patterns:
        if re.search(pattern, text, re.IGNORECASE):
            return label
    return None


_BENEFICIARY_PATTERNS: Tuple[Tuple[str, str], ...] = (
    (r"\btre\b|tunisien.{0,15}resid.{0,15}etranger", "TRE"),
    (r"\bnon[- ]r[ée]sid", "non_resident"),
    (r"\bresid.{0,15}tunisie\b", "resident"),
    (r"\bPME\b|petites et moyennes entreprises", "PME"),
    (r"\bstartup\b", "Startup"),
    (r"\bpersonne\s+physique\b", "Personne physique"),
    (r"\bpersonne\s+morale\b|\bsoci[ée]t[ée]\b", "Personne morale"),
    (r"\binvestisseur(?:s)?\s+[ée]tranger", "Investisseur étranger"),
    (r"\bagriculteur\b|\bsecteur\s+agricole\b", "Agriculteur"),
    (r"\bexportateur\b", "Exportateur"),
    (r"\bimportateur\b", "Importateur"),
    (r"\bsalari[eé]\b", "Salarié"),
    (r"\bretrait[eé]\b|\bpension\b", "Retraité"),
    (r"\bassociation\b", "Association"),
)

_EMPLOYMENT_PATTERNS: Tuple[Tuple[str, str], ...] = (
    (r"\bsalari[eé]\b|\bemploy[eé]\b", "Salarié"),
    (r"\bind[ée]pendant\b|\bprofession\s+lib[ée]rale\b|\bauto[- ]entrepreneur\b", "Indépendant"),
    (r"\bretrait[eé]\b|\bpension\b", "Retraité"),
    (r"\bsoci[ée]t[ée]\b|\bentreprise\b|\bPME\b", "Entreprise"),
)

_ENTITY_PATTERNS: Tuple[Tuple[str, str], ...] = (
    (r"\bpersonne\s+physique\b", "Personne physique"),
    (r"\bpersonne\s+morale\b", "Personne morale"),
    (r"\bassociation\b", "Association"),
    (r"\bentreprise\b|\bsoci[ée]t[ée]\b|\bPME\b", "Entreprise"),
    (r"\badministration\b|\b[ée]tablissement\s+public\b|\bEtat\b", "Administration"),
)

_SECTOR_PATTERNS: Tuple[Tuple[str, str], ...] = (
    (r"\btourisme\b|\bh[ôo]tel\b|\bhotellerie\b", "Tourisme"),
    (r"\bagricol\b|\bp[êe]che\b|\b[ée]levage\b", "Agriculture"),
    (r"\bindustr\b|\bmanufactur\b", "Industrie"),
    (r"\bsant[ée]\b|\bh[ôo]pital\b|\bm[ée]dic", "Santé"),
    (r"\b[ée]nerg\b|\bphotovolta\b|\bsolaire\b|\b[ée]olien\b", "Énergie"),
    (r"\bnum[ée]rique\b|\bTIC\b|\binformatique\b|\bdigital\b", "Numérique"),
    (r"\btransport\b|\blogistique\b", "Transport"),
    (r"\b[ée]ducation\b|\benseignement\b|\buniversit[ée]\b", "Education"),
)

_ADVANTAGE_PATTERNS: Tuple[Tuple[str, str], ...] = (
    (r"\bexon[ée]ration\b|\bsuspension\s+de\s+la\s+taxe\b", "Exonération"),
    (r"\bprime(?:s)?\s+d['']investissement\b|\bprime\s+de\s+d[ée]veloppement\b", "Prime"),
    (r"\bsubvention(?:s)?\b|\baide(?:s)?\s+financi", "Subvention"),
    (r"\bd[ée]duction\b|\babattement\b", "Déduction"),
    (r"\bcr[ée]dit\s+d['']imp[ôo]t\b", "Crédit d'impôt"),
    (r"\bfranchise\b", "Franchise"),
    (r"\br[ée]duction\b", "Réduction"),
)


def extract_legal_metadata(
    text: str,
    *,
    legal_domain: LegalDomain,
) -> Dict[str, Optional[str]]:
    """Extrait les métadonnées juridiques structurées (Phase 2)."""
    combined = text or ""
    domain_label = {
        "finance": "Finance",
        "investment": "Investment",
        "exchange": "Exchange",
        "company": "Company",
    }.get(legal_domain, legal_domain.capitalize() if legal_domain else None)

    beneficiary = _first_match(_BENEFICIARY_PATTERNS, combined)
    employment = _first_match(_EMPLOYMENT_PATTERNS, combined)
    entity = _first_match(_ENTITY_PATTERNS, combined)
    sector = _first_match(_SECTOR_PATTERNS, combined)
    advantage = _first_match(_ADVANTAGE_PATTERNS, combined)

    if not advantage:
        tags = extract_unified_tags(combined, max_tags=5)
        if any(t in tags for t in ("exoneration", "tax_incentive", "franchise")):
            advantage = "Exonération"
        elif "subsidy" in tags or "investment_prime" in tags:
            advantage = "Prime"
        elif "tax_credit" in tags:
            advantage = "Crédit d'impôt"
        elif "reduction" in tags:
            advantage = "Réduction"
        else:
            advantage = "Aucun"

    if not employment and beneficiary in ("Salarié", "Retraité", "Entreprise"):
        employment = beneficiary if beneficiary != "Entreprise" else "Entreprise"

    return {
        "beneficiary_type": beneficiary,
        "employment_status": employment or ("Sans objet" if not beneficiary else None),
        "entity_type": entity,
        "legal_domain": domain_label,
        "sector": sector,
        "advantage_type": advantage,
    }


def derive_legal_topic(tags: Sequence[str]) -> Optional[str]:
    """Topic principal dérivé des tags pour search_text."""
    if not tags:
        return None
    priority = (
        "tre", "vat", "customs", "income_tax", "corporate_tax",
        "investment_law", "investment_prime", "exchange", "photovoltaic",
        "pme", "startup", "tourism", "agriculture", "vehicle",
    )
    tag_set = set(tags)
    for p in priority:
        if p in tag_set:
            return p
    return tags[0]
