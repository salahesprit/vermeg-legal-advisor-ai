"""Parser juridique — transforme fragments de texte en faits métier structurés.

Couche intermédiaire :
    Article / chunk → LegalFact (label, description, type, sources)
                     → KnowledgeGraph → Renderer

Règle d'extraction : condenser / nettoyer le texte juridique, ne pas inventer
d'intitulé de catalogue (« régime préférentiel », « importation de biens… »)
lorsque le chunk contient déjà les termes légaux (exonération, franchise, etc.).
Les templates ne servent de secours que pour les fragments orphelins.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import List, Optional, Sequence

from investment_engine.agents.base import LegalFactEntry
from investment_engine.agents.fact_classifier import (
    FactType,
    classify_fact_type,
    is_real_legal_condition,
)
from investment_engine.domain_detection import LegalDomain

# ---------------------------------------------------------------------------
# Catalogue de connaissances juridiques (patterns → objet métier)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FactTemplate:
    """Modèle de fait juridique reconnu."""

    pattern: re.Pattern[str]
    category: FactType
    label: str
    description: str
    nature: str = ""
    conditions: tuple[str, ...] = ()
    beneficiaries: tuple[str, ...] = ()
    exceptions: tuple[str, ...] = ()


_TRE_BENEFICIARY = "Tunisiens Résidant à l'Étranger"

_TEMPLATES: tuple[FactTemplate, ...] = (
    # --- TRE (avant les motifs trop génériques) ---
    FactTemplate(
        pattern=re.compile(
            r"(?:[ée]quipement|biens?\s+d['']?[ée]quipement|biens?\s+d['']?investissement)"
            r".{0,80}(?:exon[ée]ration|r[ée]duction|droits?|taxes?|TVA)|"
            r"exon[ée]ration.{0,40}(?:droits?|taxes?).{0,40}[ée]quipement|"
            r"importation.{0,40}(?:biens?\s+d['']?)?[ée]quipement",
            re.I,
        ),
        category=FactType.ADVANTAGE,
        label="Importation de biens d'équipement",
        description=(
            "Exonération ou réduction de certains droits et taxes "
            "sur les équipements destinés à un projet d'investissement."
        ),
        nature="Avantage douanier",
        beneficiaries=(_TRE_BENEFICIARY,),
        exceptions=("Certains véhicules et matériels sont exclus",),
    ),
    FactTemplate(
        pattern=re.compile(
            r"franchise\s+(?:douani[èe]re|fiscale)|"
            r"all[èe]gement\s+douanier|"
            r"r[ée]gime\s+pr[ée]f[ée]rentiel.{0,40}"
            r"(?:tunisien|r[ée]sid|[ée]tranger|\bTRE\b)",
            re.I,
        ),
        category=FactType.ADVANTAGE,
        label="Régime préférentiel à l'importation",
        description=(
            "Franchise ou allègement douanier sur certains équipements "
            "importés pour un projet d'investissement."
        ),
        nature="Avantage douanier",
        beneficiaries=(_TRE_BENEFICIARY,),
        exceptions=("Certains véhicules et matériels sont exclus du régime préférentiel",),
    ),
    FactTemplate(
        pattern=re.compile(
            r"suspension.{0,40}(?:TVA|taxe\s+sur\s+la\s+valeur).{0,40}[ée]quipement|"
            r"(?:TVA|taxe\s+sur\s+la\s+valeur).{0,40}suspension.{0,40}[ée]quipement",
            re.I,
        ),
        category=FactType.ADVANTAGE,
        label="Suspension de TVA sur équipements",
        description="Suspension de la TVA lors de l'acquisition d'équipements dans certains cas.",
        nature="Avantage fiscal",
        beneficiaries=(_TRE_BENEFICIARY,),
    ),
    FactTemplate(
        pattern=re.compile(
            r"(?:investissement|participation).{0,50}"
            r"(?:tunisien.{0,25}r[ée]sid|r[ée]sid.{0,20}[ée]tranger|\bTRE\b)|"
            r"(?:tunisien.{0,25}r[ée]sid|r[ée]sid.{0,20}[ée]tranger|\bTRE\b).{0,50}"
            r"(?:investissement|avantages?\s+fisc)",
            re.I,
        ),
        category=FactType.ADVANTAGE,
        label="Régime préférentiel d'investissement TRE",
        description=(
            "Régime préférentiel pour certains investissements réalisés "
            "par des Tunisiens résidant à l'étranger."
        ),
        nature="Avantage fiscal",
        beneficiaries=(_TRE_BENEFICIARY,),
    ),
    FactTemplate(
        pattern=re.compile(
            r"transfert.{0,30}devises?|"
            r"effectuer\s+des\s+transferts\s+de\s+devises",
            re.I,
        ),
        category=FactType.ADVANTAGE,
        label="Transferts de devises",
        description=(
            "Possibilité d'effectuer des transferts de devises "
            "dans les conditions prévues par le Code des changes."
        ),
        nature="Faculté de change",
        beneficiaries=(_TRE_BENEFICIARY,),
    ),
    # --- Primes / fiscalité générale ---
    FactTemplate(
        pattern=re.compile(r"prime\s+de\s+d[ée]veloppement\s+durable", re.I),
        category=FactType.ADVANTAGE,
        label="Prime de développement durable",
        description="Prime accordée aux projets respectant les critères environnementaux.",
        nature="Avantage financier",
        beneficiaries=("Entreprises et projets éligibles",),
    ),
    FactTemplate(
        pattern=re.compile(r"prime\s+de\s+d[ée]veloppement\s+r[ée]gional|d[ée]veloppement\s+r[ée]gional", re.I),
        category=FactType.ADVANTAGE,
        label="Prime de développement régional",
        description="Prime d'investissement pour les projets implantés en zone de développement régional.",
        nature="Avantage financier",
        beneficiaries=("Entreprises éligibles en ZDR",),
    ),
    FactTemplate(
        pattern=re.compile(r"prime\s+de\s+comp[ée]titivit[ée]", re.I),
        category=FactType.ADVANTAGE,
        label="Prime de compétitivité",
        description="Prime destinée à renforcer la compétitivité des projets éligibles.",
        nature="Avantage financier",
    ),
    FactTemplate(
        pattern=re.compile(r"capacit[ée]\s+d['']employabilit[ée]|employabilit[ée]", re.I),
        category=FactType.ADVANTAGE,
        label="Prime de développement de la capacité d'employabilité",
        description="Prime liée au renforcement de l'employabilité dans le cadre du projet.",
        nature="Avantage financier",
    ),
    FactTemplate(
        pattern=re.compile(r"infrastructure", re.I),
        category=FactType.ADVANTAGE,
        label="Prime d'infrastructure",
        description="Prime pouvant couvrir certaines dépenses d'infrastructure du projet.",
        nature="Avantage financier",
    ),
    FactTemplate(
        pattern=re.compile(r"totalement\s+exportatric|entreprises?\s+exportatric", re.I),
        category=FactType.ADVANTAGE,
        label="Incitations aux entreprises totalement exportatrices",
        description=(
            "Régime d'incitation applicable aux entreprises totalement exportatrices "
            "au titre de la loi sur l'investissement."
        ),
        nature="Avantage financier",
        beneficiaries=("Entreprises totalement exportatrices",),
    ),
    FactTemplate(
        pattern=re.compile(r"exon[ée]ration.{0,40}(?:imp[ôo]t|is\b|soci[ée]t[ée]s)", re.I),
        category=FactType.ADVANTAGE,
        label="Exonération d'impôt sur les sociétés",
        description="Exonération fiscale pouvant s'appliquer aux projets éligibles.",
        nature="Avantage fiscal",
    ),
    FactTemplate(
        pattern=re.compile(r"abattement", re.I),
        category=FactType.ADVANTAGE,
        label="Abattement fiscal",
        description="Abattement prévu pour les projets ou revenus éligibles.",
        nature="Avantage fiscal",
    ),
    FactTemplate(
        pattern=re.compile(r"aide\s+financi[èe]re|subvention|prime\s+d['']investissement", re.I),
        category=FactType.ADVANTAGE,
        label="Aide financière à l'investissement",
        description="Aide ou subvention pouvant être accordée aux projets éligibles.",
        nature="Avantage financier",
    ),
    FactTemplate(
        pattern=re.compile(r"domicili", re.I),
        category=FactType.OBLIGATION,
        label="Domiciliation bancaire des recettes en devises",
        description="Les recettes en devises doivent être domiciliées auprès d'une banque agréée.",
        nature="Obligation de change",
    ),
    FactTemplate(
        pattern=re.compile(r"rapatri", re.I),
        category=FactType.OBLIGATION,
        label="Rapatriement des recettes de change",
        description="Obligation de rapatrier les recettes en devises dans les délais fixés.",
        nature="Obligation de change",
        beneficiaries=(_TRE_BENEFICIARY,),
    ),
    FactTemplate(
        pattern=re.compile(r"justificatif|pièces?\s+justificatives?|obligations?\s+documentaires?", re.I),
        category=FactType.OBLIGATION,
        label="Justificatifs des opérations de commerce extérieur",
        description="Les opérations doivent être appuyées des justificatifs exigés par la réglementation.",
        nature="Obligation de change",
    ),
    FactTemplate(
        pattern=re.compile(r"d[ée]claration\s+des\s+avoirs|d[ée]clarer\s+les\s+avoirs", re.I),
        category=FactType.OBLIGATION,
        label="Déclaration des avoirs à l'étranger",
        description="Obligation de déclarer les avoirs détenus à l'étranger selon la réglementation des changes.",
        nature="Obligation de change",
    ),
    FactTemplate(
        pattern=re.compile(r"autorisation\s+(?:pr[ée]alable|de\s+change)|soumis\s+à\s+autorisation", re.I),
        category=FactType.OBLIGATION,
        label="Autorisation préalable de change",
        description="Certaines opérations de change sont soumises à autorisation préalable.",
        nature="Obligation de change",
    ),
    FactTemplate(
        pattern=re.compile(r"compte\s+en\s+devise|devises?\s+convertibles?", re.I),
        category=FactType.ADVANTAGE,
        label="Comptes en devises",
        description="Possibilité d'ouverture ou d'utilisation de comptes en devises selon les textes applicables.",
        nature="Faculté de change",
        beneficiaries=(_TRE_BENEFICIARY,),
    ),
    FactTemplate(
        pattern=re.compile(r"prohiber|restreindre\s+l[''](?:importation|exportation)", re.I),
        category=FactType.RESTRICTION,
        label="Restrictions à l'importation et à l'exportation",
        description="Certaines opérations d'importation ou d'exportation peuvent être prohibées ou restreintes.",
        nature="Restriction de change",
    ),
    FactTemplate(
        pattern=re.compile(
            r"exclu.{0,50}(?:privil[èe]ge|mat[ée]riel|v[ée]hicule|camion|position tarifaire)|"
            r"certains\s+v[ée]hicules?.{0,30}exclus",
            re.I,
        ),
        category=FactType.RESTRICTION,
        label="Exclusions du régime préférentiel",
        description="Certains véhicules et matériels sont exclus du régime préférentiel.",
        nature="Restriction",
        beneficiaries=(_TRE_BENEFICIARY,),
    ),
    FactTemplate(
        pattern=re.compile(
            r"b[ée]n[ée]fice\s+des\s+primes.{0,40}subordonn|respect\s+des\s+conditions|"
            r"conditions?\s+(?:d['']?)?éligibilit|agr[ée]ment",
            re.I,
        ),
        category=FactType.CONDITION,
        label="Respect des conditions d'éligibilité",
        description="Le bénéfice des avantages est subordonné au respect des conditions prévues par le texte.",
        nature="Condition d'éligibilité",
    ),
    FactTemplate(
        pattern=re.compile(r"cessation|arr[êe]t.{0,20}activit", re.I),
        category=FactType.LOSS_OF_BENEFITS,
        label="Cessation ou arrêt de l'activité du projet",
        description="La cessation d'activité peut entraîner la perte des avantages accordés.",
        nature="Perte des avantages",
    ),
)

# Fragments typiques à rejeter (débuts / milieux de phrase juridique)
_REJECT_PREFIXES = (
    "d'", "de la", "de l'", "des ", "du ", "et des", "ainsi que",
    "activités", "activites", "dans les conditions", "sous réserve",
    "sous reserve", "conformément", "selon", "au sens", "le bénéfice des",
    "le benefice des", "bénéficie des", "beneficie des", "prévues par",
    "prevues par", "visées par", "visees par", "mentionnées", "mentionnees",
)

_REJECT_CONTAINS = (
    "»",  # guillemet orphelin = découpe OCR/chunk
    "…",
    "...",
)

_ARTICLE_PREAMBLE = re.compile(
    r"^(?:le\s+)?b[ée]n[ée]fice\s+des\s+(?:primes|avantages|incitations)\b|"
    r"^sont\s+(?:éligibles|eligibles|soumis)|"
    r"^peuvent\s+b[ée]n[ée]ficier\s+des\b|"
    r"^au\s+titre\s+de\b|"
    r"^en\s+application\s+de\b",
    re.I,
)

# Renvois historiques / références à d'autres textes sans contenu normatif autonome
_HISTORICAL_REFERENCE_RE = re.compile(
    r"(?:"
    r"^\s*[-–•]\s*le\s+d[ée]cret|"
    r"^\s*le\s+d[ée]cret\s+du\s+\d|"
    r"d[ée]cret\s+du\s+\d{1,2}\s+\w+\s+19\d{2}|"
    r"relatif\s+[àa]\s+la\s+r[ée]pression|"
    r"tel\s+que\s+modifi[ée]\s+par|"
    r"promulgu[ée]\s+par\s+la\s+loi|"
    r"vis[ée]e?\s+par\s+(?:le\s+)?(?:d[ée]cret|la\s+loi)|"
    r"au\s+sens\s+(?:du|de\s+la|des)\s+(?:d[ée]cret|loi|code)\b"
    r")",
    re.I,
)

_SUBSTANTIVE_CONTENT_RE = re.compile(
    r"(?:"
    r"obligation|doit|doivent|interdit|autoris|soumis|"
    r"exon[ée]ration|prime|avantage|rapatri|domicili|"
    r"proc[ée]dure|d[ée]lai|sanction|amende|"
    r"b[ée]n[ée]ficie|peut\s+(?:ouvrir|effectuer|importer)"
    r")",
    re.I,
)


def is_historical_or_cross_reference(text: str) -> bool:
    """True si le texte est un renvoi historique / citation d'un autre texte, sans norme."""
    raw = (text or "").strip()
    if not raw:
        return True
    if _HISTORICAL_REFERENCE_RE.search(raw):
        # Garder si une vraie obligation / droit / procédure est aussi décrite
        if not _SUBSTANTIVE_CONTENT_RE.search(raw):
            return True
        # Renvoi pur du type « - le décret du … relatif à … »
        if re.match(r"^\s*[-–•]?\s*le\s+d[ée]cret\b", raw, re.I):
            return True
    return False


def is_condition_like_beneficiary(text: str) -> bool:
    """True si le libellé est une condition d'éligibilité, pas un bénéficiaire."""
    low = (text or "").casefold()
    return bool(
        re.search(
            r"projet\s+d['']?investissement\s+[ée]ligible|"
            r"projets?\s+d['']?investissement|"
            r"acquisition\s+d['']?[ée]quipements?|"
            r"conditions?\s+d['']?[ée]ligibilit|"
            r"modalit[ée]s?\s+(?:fix[ée]es?\s+)?par",
            low,
        )
    )


def sanitize_beneficiaries_and_conditions(
    beneficiaries: List[str],
    conditions: List[str],
) -> tuple[List[str], List[str]]:
    """Déplace les faux bénéficiaires vers les conditions."""
    clean_ben: List[str] = []
    clean_cond = list(conditions or [])
    seen_cond = {re.sub(r"\s+", " ", c.strip().casefold()) for c in clean_cond if c}
    for ben in beneficiaries or []:
        if is_condition_like_beneficiary(ben):
            key = re.sub(r"\s+", " ", ben.strip().casefold())
            # Normaliser le libellé condition
            normalized = ben.strip()
            nkey = re.sub(r"\s+", " ", normalized.casefold())
            if nkey not in seen_cond:
                clean_cond.append(normalized)
                seen_cond.add(nkey)
            continue
        clean_ben.append(ben)
    return clean_ben, clean_cond


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text).strip().casefold()


def is_raw_fragment(text: str) -> bool:
    """True si le texte est un morceau de phrase, pas une connaissance."""
    raw = (text or "").strip()
    if not raw:
        return True
    if is_historical_or_cross_reference(raw):
        return True
    lowered = raw.casefold().lstrip("«\"' -–•")
    words = lowered.split()

    if len(words) < 4 and not re.search(r"prime|exon|domicili|rapatri", lowered):
        return True

    for prefix in _REJECT_PREFIXES:
        if lowered.startswith(prefix):
            return True

    for token in _REJECT_CONTAINS:
        if token in raw:
            return True

    # Commence par une minuscule (sauf si amorce volontaire type « prime »)
    first = raw.lstrip("«\"' -–•")
    if first and first[0].islower() and not re.match(r"^(prime|exonération|exoneration)\b", first, re.I):
        return True

    # Préambule d'article sans contenu autonome
    if _ARTICLE_PREAMBLE.search(lowered) and len(words) < 18:
        # "Le bénéfice des primes prévues par l'article 3 ..." sans liste de conditions
        if not re.search(r":\s*\S|suivantes?\s*:", raw, re.I):
            return True

    # Liste énumérative coupée ("…, de la prime…, des primes")
    if raw.count(",") >= 2 and not re.search(r"^[A-ZÀÂÄÉÈÊË]", raw):
        return True

    # Se termine par une conjonction / préposition
    if re.search(r"\b(?:de|des|du|et|ou|par|pour|aux?|les?)\s*$", lowered):
        return True

    return False


_SUBSTANTIVE_ADVANTAGE_RE = re.compile(
    r"exon[ée]ration|franchise|abattement|suspension|"
    r"droits?\s+et\s+taxes|importation|"
    r"une\s+fois\s+tous\s+les|"
    r"peut(?:vent)?\s+b[ée]n[ée]ficier|"
    r"prime\s+de|subvention|"
    r"[àa]\s+condition|sous\s+r[ée]serve|subordonn",
    re.I,
)

_FREQUENCY_EXTRACT_RE = re.compile(
    r"une\s+fois\s+tous\s+les\s+(?:\w+\s+)?(?:dix\s+)?ans|"
    r"une\s+fois\s+tous\s+les\s+\d+\s+ans|"
    r"tous\s+les\s+\d+\s+ans",
    re.I,
)


def is_article_title_like(text: str) -> bool:
    """True si le texte ressemble à un intitulé d'article / rubrique, pas un fait."""
    raw = re.sub(r"\s+", " ", (text or "").strip())
    if not raw:
        return True
    head = raw.split(" : ", 1)[0].strip()
    if re.match(
        r"^(?:"
        r"r[ée]vision\s+des\s+avantages|"
        r"avantages?\s+fiscaux?\s+au\s+profit|"
        r"dispositions?\s+relatives?|"
        r"mesures?\s+(?:fiscales?|nouvelles?)|"
        r"champ\s+d['']application|"
        r"objet\s*:|"
        r"b[ée]n[ée]ficiaires?\s*:|"
        r"conditions?\s+de\s+(?:leur\s+)?octroi|"
        r"le\s+pr[ée]sent\s+article"
        r")\b",
        head,
        re.I,
    ):
        if not _SUBSTANTIVE_ADVANTAGE_RE.search(raw):
            return True
    words = head.split()
    if len(words) <= 8 and not _SUBSTANTIVE_ADVANTAGE_RE.search(head):
        if re.search(r"avantages?|dispositions?|mesures?|r[ée]vision", head, re.I):
            return True
    return False


def _enrich_from_body_signals(
    raw: str,
    *,
    category: FactType,
    description: str,
    conditions: List[str],
    beneficiaries: List[str],
    exceptions: List[str],
    nature: str,
) -> tuple[str, List[str], List[str], List[str], str]:
    """Enrichit description / conditions / exceptions depuis le corps du texte."""
    if category != FactType.ADVANTAGE:
        return description, conditions, beneficiaries, exceptions, nature

    freq = _FREQUENCY_EXTRACT_RE.search(raw)
    if freq:
        freq_text = freq.group(0).strip()
        if not any(freq_text.casefold() in (c or "").casefold() for c in conditions):
            conditions = list(conditions) + [f"Fréquence : {freq_text}"]

    if is_article_title_like(description) or not description:
        if re.search(r"exon[ée]ration|droits?\s+et\s+taxes|importation", raw, re.I):
            description = (
                "Exonération ou réduction de certains droits et taxes "
                "sur l'importation, dans les conditions prévues par les textes."
            )
            if not nature or nature in ("Avantage ou incitation", "Avantage"):
                nature = "Avantage douanier / fiscal"
        elif re.search(r"abattement", raw, re.I):
            description = "Abattement fiscal prévu pour les projets ou revenus éligibles."
            nature = nature or "Avantage fiscal"

    if freq and description and "dix ans" not in description.casefold() and "tous les" not in description.casefold():
        description = description.rstrip(".") + f" ({freq.group(0).strip()})."

    if re.search(r"v[ée]hicule|mat[ée]riel|exclu", raw, re.I) and not exceptions:
        exceptions = ["Certains véhicules et matériels sont exclus"]

    if re.search(
        r"tunisien(?:ne)?s?\s+r[ée]sid(?:ant|ents?)|r[ée]sid(?:ant|ents?)\s+[àa]\s+l['']?[ée]tranger|\bTRE\b",
        raw,
        re.I,
    ):
        if not any(re.search(r"\bTRE\b|r[ée]sid", b or "", re.I) for b in beneficiaries):
            beneficiaries = list(beneficiaries) + ["Tunisiens résidant à l'étranger (TRE)"]

    # Conditions d'éligibilité présentes dans le corps (projet / équipements)
    for pattern, label_cond in (
        (
            r"projet\s+d['']?investissement(?:\s+[ée]ligible)?|"
            r"r[ée]alisation\s+de\s+projets|participation\s+dans\s+des\s+projets",
            "Projet d'investissement éligible",
        ),
        (
            r"[ée]quipements?\s+destin[ée]s|acquisition\s+d['']?[ée]quipements?",
            "Équipements destinés au projet",
        ),
    ):
        if re.search(pattern, raw, re.I):
            if not any(label_cond.casefold() in (c or "").casefold() for c in conditions):
                m = re.search(pattern, raw, re.I)
                snippet = m.group(0).strip() if m else label_cond
                if not any(snippet.casefold() in (c or "").casefold() for c in conditions):
                    conditions = list(conditions) + [snippet if len(snippet) > 8 else label_cond]

    return description, conditions, beneficiaries, exceptions, nature


def match_template(text: str) -> Optional[FactTemplate]:
    for template in _TEMPLATES:
        if template.pattern.search(text or ""):
            return template
    return None


def _condense_legal_text(text: str, *, max_len: int = 280) -> str:
    """Nettoie / condense sans changer la nature juridique du texte."""
    raw = re.sub(r"\s+", " ", (text or "").strip())
    raw = re.sub(r"^(?:alin[ée]a\s+\d+\s*\([^)]*\)\s*:?\s*)", "", raw, flags=re.I)
    raw = re.sub(r"^\d+\)\s*", "", raw)
    raw = raw.strip(" :;,-")
    return raw


def _legal_title_from_text(text: str, fallback: str = "") -> str:
    """Intitulé ancré dans les termes du texte (pas un catalogue inventé)."""
    raw = re.sub(r"\s+", " ", (text or "").strip())
    if not raw:
        return fallback

    # Extraire uniquement des locutions présentes dans le chunk
    extractors: tuple[re.Pattern[str], ...] = (
        re.compile(
            r"(exon[ée]ration\s+totale\s+ou\s+partielle"
            r"(?:\s+au\s+titre\s+de\s+l['']?importation[^.]{0,80})?)",
            re.I,
        ),
        re.compile(
            r"(exon[ée]ration\s+(?:des\s+|du\s+paiement\s+des\s+)?"
            r"droits?\s+et\s+taxes[^.]{0,80})",
            re.I,
        ),
        re.compile(
            r"(franchise\s+totale\s+ou\s+partielle"
            r"(?:\s+des\s+droits\s+et\s+taxes[^.]{0,60})?)",
            re.I,
        ),
        re.compile(
            r"(avantages?\s+fiscaux?\s+(?:au\s+profit\s+)?(?:des\s+)?"
            r"(?:Tunisiens?\s+r[ée]sidents?\s+[àa]\s+l['']?[ée]tranger|TRE)"
            r"[^.]{0,40})",
            re.I,
        ),
        re.compile(
            r"(suspension\s+de\s+(?:la\s+)?(?:TVA|taxe\s+sur\s+la\s+valeur\s+ajout[ée]e)"
            r"[^.]{0,60})",
            re.I,
        ),
        re.compile(r"(abattement\s+fiscal[^.]{0,50})", re.I),
        re.compile(
            r"(prime\s+de\s+(?:d[ée]veloppement\s+(?:r[ée]gional|durable)|"
            r"comp[ée]titivit[ée]|infrastructure|"
            r"d[ée]veloppement\s+de\s+la\s+capacit[ée]\s+d['']employabilit[ée]))",
            re.I,
        ),
        re.compile(
            r"(facilitation\s+du\s+paiement\s+de\s+la\s+redevance[^.]{0,60})",
            re.I,
        ),
    )
    for pattern in extractors:
        m = pattern.search(raw)
        if not m:
            continue
        snippet = re.sub(r"\s+", " ", m.group(1)).strip(" :;,-")
        if len(snippet) < 8:
            continue
        title = snippet[0].upper() + snippet[1:]
        return title

    # Phrase d'ouverture « Les TRE bénéficient de … »
    m = re.search(
        r"((?:Les\s+)?[Tt]unisiens?\s+r[ée]sidents?\s+[àa]\s+l['']?[ée]tranger"
        r"[^,.]{0,20}(?:b[ée]n[ée]ficient|peuvent\s+b[ée]n[ée]ficier)\s+de\s+"
        r"[^.]{10,200})",
        raw,
    )
    if m:
        title = re.sub(r"\s+", " ", m.group(1)).strip(" :;,-")
        title = title[0].upper() + title[1:]
        return title

    if fallback and not re.search(
        r"r[ée]gime\s+pr[ée]f[ée]rentiel|importation\s+de\s+biens\s+d['']?[ée]quipement",
        fallback,
        re.I,
    ):
        return fallback
    return _derive_label(raw, FactType.ADVANTAGE)


def split_advantage_units(text: str) -> List[str]:
    """Découpe un article/chunk en unités d'avantage distinctes.

    Chaque unité conserve le texte juridique source (pas de reformulation).
    """
    raw = re.sub(r"\s+", " ", (text or "").strip())
    if not raw:
        return []

    # Alinéas numérotés 1) 2) …
    numbered = re.split(r"(?=(?:^|\s)\d+\)\s+)", raw)
    units = [u.strip() for u in numbered if u and u.strip()]
    if len(units) >= 2:
        return [u for u in units if _SUBSTANTIVE_ADVANTAGE_RE.search(u)]

    # Puces « - » entre avantages
    bullets = re.split(r"(?<=\.)\s*[-–•]\s+", raw)
    if len(bullets) >= 2:
        out = [b.strip() for b in bullets if b.strip() and _SUBSTANTIVE_ADVANTAGE_RE.search(b)]
        if len(out) >= 2:
            return out

    # Phrases distinctes portant chacune un avantage
    sentences = [
        re.sub(r"\s+", " ", s).strip()
        for s in re.split(r"(?<=[.!?])\s+", raw)
        if s and s.strip()
    ]
    adv_sentences = [s for s in sentences if _SUBSTANTIVE_ADVANTAGE_RE.search(s)]
    if len(adv_sentences) >= 2:
        return adv_sentences

    return [raw] if _SUBSTANTIVE_ADVANTAGE_RE.search(raw) or len(raw) >= 40 else []


def parse_legal_fact(
    text: str,
    *,
    domain: Optional[LegalDomain] = None,
    sources: Optional[Sequence[str]] = None,
    question: str = "",
    forced_category: Optional[FactType] = None,
) -> Optional[LegalFactEntry]:
    """Convertit un fragment brut en LegalFactEntry propre, ou None si inexploitable."""
    from investment_engine.agents.fact_dedupe import filter_sources_for_domain

    raw = re.sub(r"\s+", " ", (text or "").strip())
    if not raw:
        return None

    def _trace_parse(result):
        try:
            from investment_engine.agents.advantage_lifecycle_trace import (
                adv_lifecycle_enabled,
                log_parse_result,
                stage,
            )

            if not adv_lifecycle_enabled():
                return result
            # Journaliser chaque parse d'avantage (ou tentative ADVANTAGE)
            if forced_category == FactType.ADVANTAGE or (
                result is not None and getattr(result, "fact_type", None) == "advantage"
            ) or (
                result is None and re.search(r"avantage|exon|prime|franchise|suspension", raw, re.I)
            ):
                stage("2.parse_legal_fact", extra=f"domain={domain or '?'} raw={raw[:80]!r}")
                log_parse_result(raw, result, domain=domain or "", forced_category=forced_category)
                if result is not None and getattr(result, "fact_type", None) == "advantage":
                    from investment_engine.agents.advantage_lifecycle_trace import item

                    item(
                        "PARSED",
                        result,
                        score=getattr(result, "score", None),
                        article="; ".join((result.sources or [])[:2]),
                    )
        except Exception:
            pass
        return result

    # Renvois historiques (ex. décret 1945) — jamais une obligation / un avantage
    if is_historical_or_cross_reference(raw):
        return _trace_parse(None)

    template = match_template(raw)

    # Intitulé d'article sans substance → pas un avantage affichable
    if is_article_title_like(raw) and template is None and not _SUBSTANTIVE_ADVANTAGE_RE.search(raw):
        if forced_category == FactType.ADVANTAGE:
            return _trace_parse(None)
        category = FactType.DESCRIPTION
        label = _derive_label(raw, category)
        return _trace_parse(LegalFactEntry(
            text=label,
            domains=[domain] if domain else [],
            sources=list(sources or [])[:3],
            fact_type=category.value,
            category=category.value,
            label=label,
            description=_derive_description(raw, category),
            nature="Description",
            relevance=0.3,
            question_match=False,
            question_score=0.2,
            importance=0.2,
            score=0.2,
        ))

    # Rejeter les fragments sauf s'ils matchent un template connu (on reconstruit alors)
    if is_raw_fragment(raw) and template is None:
        return _trace_parse(None)

    if template is not None:
        category = forced_category or template.category
        # Faux positifs : cessation d'activité ≠ code des changes
        if category == FactType.LOSS_OF_BENEFITS and domain == "exchange":
            return _trace_parse(None)
        if category == FactType.ADVANTAGE and domain == "exchange":
            # Les primes d'investissement ne sont pas des avantages de change
            if re.search(r"prime|investissement|zdr|r[ée]gional", template.label, re.I):
                return _trace_parse(None)
            # Avantages fiscaux TRE → pas dans la section change
            if template.nature == "Avantage fiscal":
                return _trace_parse(None)
        # Toujours ancrer label/description dans le texte pour les avantages.
        # Les templates ne fournissent que category / nature / bénéficiaires de secours.
        if category == FactType.ADVANTAGE:
            label = _legal_title_from_text(raw, fallback="")
            if not label:
                label = _derive_label(raw, category)
            # Interdire les libellés catalogue même en fallback
            if re.search(
                r"^(?:importation\s+de\s+biens\s+d['']?[ée]quipement|"
                r"r[ée]gime\s+pr[ée]f[ée]rentiel)",
                label,
                re.I,
            ):
                label = _derive_label(raw, category)
            description = _condense_legal_text(raw)
            nature = template.nature or _derive_nature(category, raw)
            conditions = []
            beneficiaries = list(template.beneficiaries)
            exceptions = list(template.exceptions)
        elif is_raw_fragment(raw):
            label = template.label
            description = template.description
            nature = template.nature
            conditions = []
            beneficiaries = list(template.beneficiaries)
            exceptions = list(template.exceptions)
        else:
            label = _legal_title_from_text(raw, fallback=template.label) if category == FactType.ADVANTAGE else template.label
            description = _condense_legal_text(raw) if category == FactType.ADVANTAGE else template.description
            nature = template.nature
            conditions = []
            beneficiaries = list(template.beneficiaries)
            exceptions = list(template.exceptions)
        # Garder le libellé canonique du template pour les conditions
        if category == FactType.CONDITION:
            label = template.label
            if not description:
                description = _derive_description(raw, category)
        description, conditions, beneficiaries, exceptions, nature = _enrich_from_body_signals(
            raw,
            category=category,
            description=description,
            conditions=conditions,
            beneficiaries=beneficiaries,
            exceptions=exceptions,
            nature=nature,
        )
        display = f"{label} : {description}" if description else label
    else:
        if is_raw_fragment(raw):
            return _trace_parse(None)
        category = forced_category or classify_fact_type(raw, question=question, domain=domain)
        if category == FactType.OTHER:
            return _trace_parse(None)
        if category == FactType.LOSS_OF_BENEFITS and domain == "exchange":
            return _trace_parse(None)
        if category == FactType.ADVANTAGE and is_article_title_like(raw) and not _SUBSTANTIVE_ADVANTAGE_RE.search(raw):
            return _trace_parse(None)
        label = _derive_label(raw, category)
        description = _derive_description(raw, category)
        nature = _derive_nature(category, raw)
        conditions = []
        beneficiaries = []
        exceptions = []
        description, conditions, beneficiaries, exceptions, nature = _enrich_from_body_signals(
            raw,
            category=category,
            description=description,
            conditions=conditions,
            beneficiaries=beneficiaries,
            exceptions=exceptions,
            nature=nature,
        )
        display = f"{label} : {description}" if description and description != label else label

    # Enrichissement profil TRE depuis la question / le texte
    tre_ctx = bool(
        re.search(
            r"tunisien.{0,25}r[ée]sid|r[ée]sid.{0,20}[ée]tranger|\bTRE\b|"
            r"diaspora|expatri",
            f"{question} {raw}",
            re.I,
        )
    )
    if tre_ctx and not beneficiaries and category in (
        FactType.ADVANTAGE, FactType.CONDITION, FactType.RESTRICTION, FactType.OBLIGATION,
    ):
        beneficiaries = [_TRE_BENEFICIARY]
    if tre_ctx and category == FactType.ADVANTAGE and nature in ("", "Avantage ou incitation"):
        if domain == "exchange" or re.search(r"devise|transfert|rapatri|compte", raw, re.I):
            nature = "Faculté de change"
        else:
            nature = "Avantage fiscal"
    # Ne pas injecter de conditions par défaut : elles doivent provenir du chunk ou du template.
    if (
        tre_ctx
        and not exceptions
        and category == FactType.ADVANTAGE
        and re.search(r"v[ée]hicule|exclu|mat[ée]riel", raw, re.I)
    ):
        exceptions = ["Certains véhicules et matériels sont exclus"]

    beneficiaries, conditions = sanitize_beneficiaries_and_conditions(beneficiaries, conditions)

    if category == FactType.OTHER:
        return _trace_parse(None)
    if category == FactType.CONDITION and not is_real_legal_condition(raw):
        category = FactType.DESCRIPTION

    # Dernier enrichissement + rejet des avantages-titres
    description, conditions, beneficiaries, exceptions, nature = _enrich_from_body_signals(
        raw,
        category=category,
        description=description,
        conditions=conditions,
        beneficiaries=beneficiaries,
        exceptions=exceptions,
        nature=nature,
    )
    if description and label:
        display = f"{label} : {description}"
    if category == FactType.ADVANTAGE and is_article_title_like(label) and (
        not description or is_article_title_like(description)
    ):
        return _trace_parse(None)

    clean_sources = list(sources or [])[:3]
    if domain and clean_sources:
        filtered = filter_sources_for_domain(clean_sources, domain)
        # Ne jamais effacer toute la provenance : si le filtre domaine vide
        # la liste (ex. LF citée via agent investment), conserver les sources brutes.
        clean_sources = filtered if filtered else clean_sources

    return _trace_parse(LegalFactEntry(
        text=display,
        domains=[domain] if domain else [],
        sources=clean_sources,
        conditions=conditions[:3],
        fact_type=category.value,
        category=category.value,
        label=label,
        nature=nature,
        beneficiaries=beneficiaries[:3],
        exceptions=exceptions[:3],
        description=description,
        relevance=0.7,
        question_match=True,
        question_score=0.7,
        importance=0.7,
        score=0.7,
    ))


def parse_fact_list(
    items: Sequence[str],
    *,
    domain: Optional[LegalDomain] = None,
    sources: Optional[Sequence[str]] = None,
    question: str = "",
    forced_category: Optional[FactType] = None,
) -> List[LegalFactEntry]:
    """Parse une liste de textes bruts en faits dédupliqués."""
    out: List[LegalFactEntry] = []
    seen: set = set()
    for item in items or []:
        fact = parse_legal_fact(
            item,
            domain=domain,
            sources=sources,
            question=question,
            forced_category=forced_category,
        )
        if not fact:
            continue
        key = _normalize(fact.label or fact.text)
        if key in seen:
            continue
        seen.add(key)
        out.append(fact)
    return out


def _derive_label(text: str, category: FactType) -> str:
    raw = text.strip().rstrip(".")
    if category == FactType.CONDITION and re.search(r"condition|éligib|eligib", raw, re.I):
        return raw[0].upper() + raw[1:] if raw else raw
    if category == FactType.OBLIGATION and re.search(r"domicili", raw, re.I):
        return "Domiciliation bancaire"
    if category == FactType.OBLIGATION and re.search(r"rapatri", raw, re.I):
        return "Rapatriement des recettes"
    return raw[0].upper() + raw[1:] if raw else raw


def _derive_description(text: str, category: FactType) -> str:
    raw = re.sub(r"\s+", " ", text.strip().rstrip("."))
    return raw


def _derive_nature(category: FactType, text: str) -> str:
    mapping = {
        FactType.ADVANTAGE: "Avantage",
        FactType.CONDITION: "Condition d'éligibilité",
        FactType.OBLIGATION: "Obligation",
        FactType.RESTRICTION: "Restriction",
        FactType.LOSS_OF_BENEFITS: "Perte des avantages",
        FactType.SANCTION: "Sanction",
        FactType.PROCEDURE: "Procédure",
        FactType.BENEFICIARY: "Bénéficiaire",
        FactType.DEADLINE: "Délai",
    }
    if category == FactType.ADVANTAGE:
        kind = classify_advantage_kind_from_text(text)
        return {
            "fiscal": "Avantage fiscal",
            "customs": "Avantage douanier",
            "financial": "Avantage financier",
            "exchange": "Faculté de change",
            "other": "Avantage",
        }.get(kind, "Avantage")
    return mapping.get(category, "")


def classify_advantage_kind_from_text(text: str) -> str:
    """fiscal | customs | financial | exchange | other"""
    blob = (text or "").casefold()
    if re.search(r"change|devise|transfert|rapatri|compte\s+en\s+devise", blob):
        return "exchange"
    if re.search(
        r"douan|franchise|droit\s+de\s+douane|all[èe]gement\s+douan|"
        r"importation|tarif\s+douan",
        blob,
    ):
        return "customs"
    if re.search(r"\bprime\b|aide\s+financi|subvention|financement|incitation", blob):
        return "financial"
    if re.search(r"fiscal|tva|imp[ôo]t|exon|abattement|suspension|valeur\s+ajout", blob):
        return "fiscal"
    return "other"


def classify_advantage_kind(entry: LegalFactEntry) -> str:
    """Classe un avantage pour le rendu groupé."""
    nature = (entry.nature or "").casefold()
    if "douan" in nature:
        return "customs"
    if "financ" in nature or "prime" in nature:
        return "financial"
    if "fisc" in nature or "tva" in nature:
        return "fiscal"
    if "change" in nature or "devise" in nature:
        return "exchange"
    return classify_advantage_kind_from_text(
        f"{entry.nature} {entry.label} {entry.description} {entry.text}"
    )


__all__ = [
    "FactTemplate",
    "classify_advantage_kind",
    "classify_advantage_kind_from_text",
    "is_article_title_like",
    "is_condition_like_beneficiary",
    "is_historical_or_cross_reference",
    "is_raw_fragment",
    "match_template",
    "parse_fact_list",
    "parse_legal_fact",
    "sanitize_beneficiaries_and_conditions",
]
