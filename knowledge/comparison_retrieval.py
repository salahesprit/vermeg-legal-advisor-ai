"""Filtrage retrieval pour comparaisons juridiques A vs B — tags métier et rejet du bruit."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Tuple

from knowledge.project_profile_loader import get_project_profile, load_project_profiles

try:
    from qdrant_client.http import models as qm
except ImportError:  # pragma: no cover
    qm = None  # type: ignore


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text).lower().strip()


_STOP_TOKENS = frozenset(
    {
        "un", "une", "le", "la", "les", "des", "du", "de", "d", "et", "ou", "en",
        "au", "aux", "a", "à", "pour", "par", "sur", "dans", "avec", "sans",
        "entre", "son", "sa", "ses", "leur", "leurs", "ce", "cette", "ces",
    }
)


def _stem_token(token: str) -> str:
    """Stemming léger FR — aligne devise/devises, convertible/convertibles."""
    t = (token or "").strip().lower()
    if len(t) <= 3:
        return t
    # Alignement explicite devise ↔ devises (le strip « es » seul donne devis ≠ devise)
    if t in {"devise", "devises", "devis"}:
        return "devis"
    if t.endswith("iques") and len(t) > 6:
        return t[:-5]
    if t.endswith("ique") and len(t) > 5:
        return t[:-4]
    if t.endswith("ments") and len(t) > 6:
        return t[:-1]
    if t.endswith("es") and len(t) > 4:
        return t[:-2]
    if t.endswith("s") and len(t) > 3:
        return t[:-1]
    return t


def _modifier_regex(modifier: str) -> str:
    """Motif regex d'un modificateur avec pluriel / stem aligné (devise|devises)."""
    m = (modifier or "").strip().lower()
    stem = _stem_token(m)
    if stem == "devis":
        return r"devises?"
    # Pluriel optionnel léger pour adjectifs (bancaire/bancaires)
    if m.endswith("s") and len(m) > 3:
        return re.escape(m[:-1]) + r"s?"
    return re.escape(m) + r"s?"


def _content_tokens(text: str) -> List[str]:
    return [
        t
        for t in re.split(r"[^\wàâäéèêëïîôùûüç]+", _normalize(text))
        if len(t) >= 3 and t not in _STOP_TOKENS
    ]


def _head_and_modifiers(subject: str) -> Tuple[Optional[str], List[str]]:
    """Découpe un sujet juridique en tête + modificateurs (ex. compte + bancaire)."""
    tokens = _content_tokens(subject)
    if not tokens:
        return None, []
    return tokens[0], tokens[1:]


def _phrase_covers_modifiers(phrase_tokens: Sequence[str], modifiers: Sequence[str]) -> bool:
    if not modifiers:
        return True
    stems = {_stem_token(t) for t in phrase_tokens}
    return all(_stem_token(m) in stems for m in modifiers)


# Têtes juridiques formant des variantes typées (« compte X », …).
# Hors cette liste, le mismatch dominant ne s'applique pas (primes, TVA, …).
_VARIANT_TOPIC_HEADS = frozenset({"compte", "comptes"})
_LIGHT_CONNECTORS = frozenset(
    {"en", "de", "des", "du", "d", "a", "à", "un", "une", "le", "la", "les", "dans", "et"}
)

# Suite grammaticale après « compte », pas un modificateur de type de compte.
# Évite les faux other_hits : « compte est… », « compte dans les conditions… »,
# « compte à indiquer… », « comptes et le cas… ».
_NON_ACCOUNT_TYPE_TOKENS = frozenset(
    {
        "est", "sont", "etait", "ete", "sera", "seront",
        "conditions", "condition",
        "indiquer", "indique", "indiquee", "indiquant",
        "permettent", "permet", "permettant",
        "ouvre", "ouvert", "ouverte", "ouverts", "ouvertes",
        "fixes", "fixee", "fixees",
        "cas", "titre", "besoin", "besoins", "moyen", "moyens",
        "objet", "numero", "nom", "noms",
    }
)


def _is_account_type_modifier(token: str) -> bool:
    """True si le token peut être un modificateur de type (« startup », « spécial », …)."""
    t = (token or "").strip().lower()
    if len(t) < 2 or t.isdigit():
        return False
    stem = _stem_token(t)
    if t in _NON_ACCOUNT_TYPE_TOKENS or stem in _NON_ACCOUNT_TYPE_TOKENS:
        return False
    return True


def _is_variant_topic_head(head: str) -> bool:
    return _stem_token(head) in {_stem_token(h) for h in _VARIANT_TOPIC_HEADS}


def _has_canonical_subject_phrase(text: str, subject: str) -> bool:
    """True si « tête (+ connecteurs légers) + modificateur » apparaît (ex. compte en devises)."""
    head, modifiers = _head_and_modifiers(subject)
    if not head or not modifiers:
        return False
    norm = _normalize(text)
    subj_norm = _normalize(subject)
    if len(subj_norm) >= 6 and subj_norm in norm:
        return True
    head_stem = _stem_token(head)
    primary = modifiers[0]
    primary_stem = _stem_token(primary)
    pattern = re.compile(
        rf"\b{re.escape(head_stem)}s?\s+((?:[\wàâäéèêëïîôùûüç\-]+\s*){{1,6}})",
        re.I,
    )
    for match in pattern.finditer(norm):
        raw_tokens = [
            t
            for t in re.split(r"[^\wàâäéèêëïîôùûüç]+", match.group(1).lower())
            if t
        ]
        # Ignore connecteurs légers ; le premier token de contenu doit être le modificateur
        content = [t for t in raw_tokens if t not in _LIGHT_CONNECTORS and len(t) >= 2]
        if (
            content
            and _is_account_type_modifier(content[0])
            and _stem_token(content[0]) == primary_stem
        ):
            return True
    return False


def dominant_topic_mismatch(text: str, subject: str) -> bool:
    """True si le chunk traite majoritairement une variante différente du sujet.

    Exemple générique :
    sujet « compte bancaire » vs texte centré sur « compte X … » (X ≠ bancaire)
    → mismatch. Aucune liste de mots exclus (startup, convertible, …).

    Le premier modificateur du sujet doit être le premier token de contenu
    après la tête (« compte startup … » ≠ « compte … devises »).

    Si la phrase sujet canonique est présente (ex. « comptes en devises »),
    les co-mentions de variantes (startup, professionnel, …) ne provoquent
    plus de rejet — le sujet demandé n'est pas absent.
    """
    head, modifiers = _head_and_modifiers(subject)
    if not head or not modifiers:
        return False
    if not _is_variant_topic_head(head):
        return False

    # Phrase canonique présente → pas de mismatch (coexistence de sous-types OK)
    if _has_canonical_subject_phrase(text, subject):
        return False

    primary = modifiers[0]
    primary_stem = _stem_token(primary)
    norm = _normalize(text)
    head_stem = _stem_token(head)
    pattern = re.compile(
        rf"\b{re.escape(head_stem)}s?\s+((?:[\wàâäéèêëïîôùûüç\-]+\s*){{1,5}})",
        re.I,
    )
    subject_hits = 0
    other_hits = 0
    for match in pattern.finditer(norm):
        raw_tokens = [
            t
            for t in re.split(r"[^\wàâäéèêëïîôùûüç]+", match.group(1).lower())
            if t
        ]
        content = [t for t in raw_tokens if t not in _LIGHT_CONNECTORS and len(t) >= 2]
        if not content:
            continue
        if not _is_account_type_modifier(content[0]):
            continue
        if _stem_token(content[0]) == primary_stem:
            subject_hits += 1
        else:
            other_hits += 1

    if other_hits > 0 and other_hits >= subject_hits:
        return True
    return False


def lacks_subject_topic_anchor(text: str, subject: str) -> bool:
    """True si un sujet multi-token à variantes n'apparaît jamais comme topic.

    Exige la phrase sujet, ou « tête + premier modificateur » dans le texte.
    Réservé aux têtes à variantes (compte …) pour ne pas casser TVA / primes.
    """
    head, modifiers = _head_and_modifiers(subject)
    if not head or not modifiers:
        return False
    if not _is_variant_topic_head(head):
        return False
    if _has_canonical_subject_phrase(text, subject):
        return False
    if dominant_topic_mismatch(text, subject):
        return True

    primary = modifiers[0]
    head_stem = _stem_token(head)
    norm = _normalize(text)
    if re.search(
        rf"\b{re.escape(head_stem)}s?\b.{{0,48}}\b{re.escape(primary)}\b",
        norm,
    ) or re.search(
        rf"\b{re.escape(primary)}\b.{{0,48}}\b{re.escape(head_stem)}s?\b",
        norm,
    ):
        # Fenêtre large sans phrase canonique : insuffisant si variante concurrente
        return True
    return True


# Verbes d'action typiques d'une mention incidente (destination / canal de paiement).
_ACTION_VERBS_RE = re.compile(
    r"\b(?:depos(?:e|ent|er|es|it|ee)|vers(?:e|ent|er|es|ee)|transfer(?:e|ent|er|es|t|ee)|"
    r"liber(?:e|ent|er|es|ee)|crediter|debiter|remettre|envoyer|domicilier|payer|"
    r"effectuer|affecter|loger|inscrire)\b",
    re.I,
)

# Préposition + article juste avant la mention du sujet → compte / destination.
_DESTINATION_PREP_RE = re.compile(
    r"\b(?:dans|sur|vers|aupres de|par)\s+(?:un|une|le|la|les|l')\s*$",
    re.I,
)


def _subject_phrase_pattern(subject: str) -> str:
    """Motif regex du sujet (tête + modificateurs, connecteurs légers autorisés)."""
    head, modifiers = _head_and_modifiers(subject)
    if not head or not modifiers:
        return re.escape(_normalize(subject))
    conn = r"(?:en|de|des|du|d|a|à|un|une|le|la|les|\s+)*"
    head_pat = re.escape(_stem_token(head)) + r"s?"
    mod_parts = [_modifier_regex(m) for m in modifiers]
    # compte [en] devises / compte bancaire (singulier et pluriel)
    inner = conn.join([""] + mod_parts) if len(modifiers) > 1 else mod_parts[0]
    if len(modifiers) == 1:
        return rf"\b{head_pat}\s+(?:{conn})?{mod_parts[0]}\b"
    return rf"\b{head_pat}\s+{inner}\b"


def _mention_is_incidental(norm: str, start: int, end: int, subject: str) -> bool:
    """True si la mention du sujet est un objet / canal / destination, pas le sujet juridique."""
    before = norm[max(0, start - 120):start]
    local = norm[max(0, start - 50): min(len(norm), end + 50)]

    # Destination : « déposer … dans un compte … »
    if _DESTINATION_PREP_RE.search(before):
        return True
    if _ACTION_VERBS_RE.search(before[-90:]) and _DESTINATION_PREP_RE.search(before):
        return True

    # Instrument de paiement : « chèque bancaire » (≠ compte bancaire)
    head, _mods = _head_and_modifiers(subject)
    if head and _is_variant_topic_head(head):
        if re.search(r"cheque\s+bancaire", local) and not re.search(
            _subject_phrase_pattern(subject), local
        ):
            return True
        # Agent mandataire : « établissement bancaire » sans la phrase sujet
        if re.search(r"etablissement\s+bancaire", local) and not re.search(
            _subject_phrase_pattern(subject), local
        ):
            return True

    return False


def _mention_is_primary(norm: str, start: int, end: int, subject: str) -> bool:
    """True si la mention est le sujet juridique principal (régime, définition, obligation)."""
    if _mention_is_incidental(norm, start, end, subject):
        return False

    phrase_pat = _subject_phrase_pattern(subject)
    local = norm[max(0, start - 60): min(len(norm), end + 80)]

    # Régime / ouverture / titulaire du sujet (d'un, du, d un, ou forme nominale)
    if re.search(
        rf"\b(?:ouverture|regime|fonctionnement|titulaire|gestion|definition|"
        rf"ouvert)\s+(?:du|de la|des|d'un|d'une|de l'|d un|d une|de l)?\s*"
        rf"{phrase_pat}",
        local,
    ):
        return True

    # Sujet grammatical + verbe réglementaire
    if re.search(
        rf"\b{phrase_pat}\s+(?:est|doit|peut|signifie|designe|comprend|s'applique|"
        rf"est soumis|est tenu|peut etre|ne peut|sont soumis|sont tenus|"
        rf"designe|constitue|comprend|regit)",
        local,
    ):
        return True

    # Début de phrase / clause : « Le compte bancaire … »
    sent_start = norm.rfind(".", 0, start) + 1
    clause = norm[sent_start: end + 60]
    if re.search(
        rf"^\s*(?:le|la|les|l'|un|une)\s+{phrase_pat}\b",
        clause,
    ):
        return True

    return False


def _theme_centers_on_subject(theme: str, subject: str) -> bool:
    """Le titre / thème de l'article porte sur le sujet (pas une simple co-occurrence)."""
    if not theme:
        return False
    norm = _normalize(theme)
    phrase_pat = _subject_phrase_pattern(subject)
    if re.match(rf"^\s*(?:le|la|les|l'|un|une)?\s*{phrase_pat}\b", norm):
        return True
    if re.search(
        rf"\b(?:ouverture|regime|fonctionnement|definition|titulaire)\s+"
        rf"(?:du|de la|des|d'un|d'une|de l'|d un|d une|de l)?\s*{phrase_pat}",
        norm,
    ):
        return True
    return False


def detect_primary_legal_object(text: str, subject: str = "") -> str:
    """Libellé générique de l'objet juridique dominant (thème ou 1re phrase)."""
    raw = (text or "").strip()
    if not raw:
        return "unknown"
    # Thème = texte avant le premier « . » si le corps suit (format chunk)
    parts = raw.split(".", 1)
    theme = parts[0].strip()
    if len(theme) >= 15:
        return theme[:200]
    return raw[:200]


def analyze_subject_legal_role(
    text: str, subject: str,
) -> Dict[str, Any]:
    """Analyse générique : sujet demandé vs objet juridique principal du chunk.

    Une mention de la phrase sujet canonique qui n'est pas incidente (destination /
    canal de paiement) ancre le sujet — même hors cadres syntaxiques PRIMARY stricts.
    Les mentions incidentes (ex. « dans un compte bancaire ») restent rejetées.
    """
    head, modifiers = _head_and_modifiers(subject)
    applies = bool(head and modifiers and _is_variant_topic_head(head))
    norm = _normalize(text)
    phrase_pat = _subject_phrase_pattern(subject) if applies else ""
    phrase_re = re.compile(phrase_pat, re.I) if phrase_pat else None

    primary_hits = 0
    incidental_hits = 0
    canonical_hits = 0
    if phrase_re:
        for m in phrase_re.finditer(norm):
            if _mention_is_incidental(norm, m.start(), m.end(), subject):
                incidental_hits += 1
            elif _mention_is_primary(norm, m.start(), m.end(), subject):
                primary_hits += 1
            else:
                # Phrase canonique littérale, ni PRIMARY syntaxique ni incidente
                # → ancre sujet valide (évite partial_token_only sur co-occurrences
                # juridiques réelles : « comptes en devises des résidents », etc.)
                canonical_hits += 1

    theme_line = norm.split(".")[0][:250] if norm else ""
    theme_primary = _theme_centers_on_subject(theme_line, subject) if applies else False
    # Canon détecté hors phrase_re (ex. avant alignement singulier/pluriel) :
    # seulement si aucune mention n'a été classée incidente.
    canon_anchor = (
        applies
        and incidental_hits == 0
        and canonical_hits == 0
        and primary_hits == 0
        and _has_canonical_subject_phrase(text, subject)
    )

    if not applies:
        relationship = "not_variant_topic"
        is_primary = True
    elif primary_hits > 0 or theme_primary or canonical_hits > 0 or canon_anchor:
        relationship = (
            "primary_legal_subject"
            if primary_hits > 0 or theme_primary
            else "canonical_subject_mention"
        )
        is_primary = True
    elif incidental_hits > 0:
        relationship = "incidental_procedural_mention"
        is_primary = False
    elif _subject_token_hits(text, subject) > 0:
        relationship = "partial_token_only"
        is_primary = False
    else:
        relationship = "no_subject_match"
        is_primary = False

    return {
        "applies": applies,
        "primary_legal_object": detect_primary_legal_object(text, subject),
        "subject_matched": (
            primary_hits > 0
            or incidental_hits > 0
            or theme_primary
            or canonical_hits > 0
            or canon_anchor
        ),
        "relationship": relationship,
        "is_primary_legal_object": is_primary,
        "primary_mentions": primary_hits,
        "incidental_mentions": incidental_hits,
        "canonical_mentions": canonical_hits,
        "theme_centers_on_subject": theme_primary,
    }


def subject_is_primary_legal_object(text: str, subject: str) -> bool:
    """True si le sujet demandé est l'objet juridique principal du chunk (pas une mention accessoire)."""
    return analyze_subject_legal_role(text, subject)["is_primary_legal_object"]


def resolve_comparison_measure_type(subject: str) -> Optional[str]:
    """Type sémantique pour comparaisons hors profil projet (primes, comptes, etc.)."""
    if resolve_subject_project_type(subject):
        return None
    s = _normalize(subject)
    if re.search(
        r"prime|incitation|subvention|exoneration|valeur ajout|developpement regional|"
        r"competitivite|fiscal|douane",
        s,
    ):
        return "financial_incentive"
    if re.search(r"compte|devise|convertible|change|bct", s):
        return "exchange_measure"
    return None


def _incentive_subject_kind(subject: str) -> Optional[str]:
    """Sous-type pour comparaisons de primes / exonérations."""
    s = _normalize(subject)
    if re.search(r"developpement\s+regional|zones?\s+prioritaires", s):
        return "regional_development"
    if re.search(r"valeur\s+ajout|augmentation|competitivite", s):
        return "value_added"
    if re.search(r"developpement\s+durable", s):
        return "sustainable_development"
    if re.search(r"\btva\b|taxe\s+sur\s+la\s+valeur\s+ajout", s):
        return "tva_exemption"
    if re.search(r"douane|droits?\s+de\s+douane|importation", s):
        return "customs_exemption"
    return None


def _subject_token_hits(text: str, subject: str) -> int:
    """Recoupement lexical sujet ↔ chunk (fallback sans profil métier)."""
    norm = _normalize(text)
    hits = 0
    for token in _content_tokens(subject):
        if len(token) >= 4 and (token in norm or _stem_token(token) in norm):
            hits += 1
    return hits


def subject_fact_relevance_score(text: str, subject: str) -> float:
    """Score 0–1 : pertinence d'un fait LegalFacts pour le sujet de comparaison."""
    if not (text or "").strip():
        return 0.0
    if dominant_topic_mismatch(text, subject):
        return 0.15
    head, modifiers = _head_and_modifiers(subject)
    if (
        head
        and modifiers
        and _is_variant_topic_head(head)
        and not resolve_subject_project_type(subject)
        and not subject_is_primary_legal_object(text, subject)
    ):
        return 0.15
    norm = _normalize(text)
    incentive = _incentive_subject_kind(subject)

    if incentive == "regional_development":
        if re.search(
            r"prime.{0,40}valeur\s+ajout|valeur\s+ajout|augmentation.{0,20}valeur|"
            r"prime.{0,20}competitiv",
            norm,
        ):
            return 0.20
        if re.search(r"developpement\s+durable", norm) and not re.search(
            r"developpement\s+regional", norm
        ):
            return 0.25
        if re.search(
            r"developpement\s+regional|zone\s+de\s+developpement\s+regional|"
            r"prime\s+de\s+developpement\s+regional|zones?\s+prioritaires",
            norm,
        ):
            return 0.95
        if re.search(r"dispositif\s+developpement\s+regional|zone\s+de\s+developpement", norm):
            return 0.90

    elif incentive == "value_added":
        if re.search(
            r"developpement\s+regional|zone\s+de\s+developpement\s+regional|"
            r"prime\s+de\s+developpement\s+regional|zones?\s+prioritaires",
            norm,
        ) and not re.search(r"valeur\s+ajout|competitiv", norm):
            return 0.20
        if re.search(
            r"valeur\s+ajout|augmentation.{0,25}valeur|prime.{0,30}competitiv",
            norm,
        ):
            return 0.95

    elif incentive == "sustainable_development":
        if re.search(r"developpement\s+durable", norm):
            return 0.95
        if re.search(r"developpement\s+regional", norm) and "durable" not in norm:
            return 0.25

    elif incentive == "tva_exemption":
        if re.search(r"douane|droits?\s+de\s+douane", norm) and not re.search(
            r"\btva\b|taxe\s+sur\s+la\s+valeur\s+ajout", norm
        ):
            return 0.20
        if re.search(r"\btva\b|taxe\s+sur\s+la\s+valeur\s+ajout|code\s+de\s+la\s+taxe", norm):
            return 0.95

    elif incentive == "customs_exemption":
        if re.search(r"\btva\b|taxe\s+sur\s+la\s+valeur\s+ajout", norm) and not re.search(
            r"douane|droits?\s+de\s+douane", norm
        ):
            return 0.20
        if re.search(r"douane|droits?\s+de\s+douane|importation|exoneration.{0,30}douane", norm):
            return 0.95

    # Après les règles d'incitation : keywords / phrase pertinente
    keywords = keywords_for_comparison_subject(subject)
    hits = _chunk_keyword_hits(text, keywords)
    if hits >= 2:
        return 0.72
    if hits == 1:
        return 0.64

    ptype = resolve_subject_project_type(subject)
    if ptype in ("photovoltaic", "tourism"):
        return 0.70 if hits > 0 else 0.25

    if is_relevant_comparison_sentence(text, subject=subject):
        return 0.68

    if (
        not ptype
        and not incentive
        and lacks_subject_topic_anchor(text, subject)
        and hits == 0
    ):
        return 0.15

    # Libellés génériques issus des tags — faible spécificité
    if re.search(
        r"^(?:avantage fiscal|exoneration fiscale|primes et aides|dispositif de financement|"
        r"cadre investissement|loi d'investissement)",
        norm,
    ):
        return 0.45 if incentive else 0.55

    return 0.40 if incentive else 0.50


def filter_legal_facts_by_subject(
    facts: Any,
    subject: str,
    *,
    min_score: float = 0.60,
) -> None:
    """Retire in-place les faits non pertinents pour le sujet (comparaison A vs B)."""
    for cat in (
        "advantages",
        "conditions",
        "limits",
        "procedures",
        "financial_aids",
        "tax_benefits",
        "renewable_energy",
    ):
        items = list(getattr(facts, cat, []) or [])
        kept = [
            item for item in items
            if subject_fact_relevance_score(str(item), subject) >= min_score
        ]
        setattr(facts, cat, kept)


def resolve_subject_project_type(subject: str) -> Optional[str]:
    """Associe un sujet de comparaison à un profil métier (tourism, photovoltaic, …)."""
    s = _normalize(subject)
    if not s:
        return None

    # Motifs sectoriels explicites — prioritaires sur les mots-clés retrieval génériques.
    explicit: List[Tuple[re.Pattern, str]] = [
        (re.compile(r"\bagricol|\bagriculture\b|\bferme\b|\belevage\b|\belevage\b"), "agriculture"),
        (re.compile(r"\bindustriel\b|\bindustrie\b|\busine\b|\bparc\s+industriel\b"), "industry"),
        (re.compile(r"\btourist|\bhotel\b|\bhotellerie\b|\bhebergement\b"), "tourism"),
        (re.compile(r"\bphotovolta|\bsolaire\b|\brenouvelable\b|\benr\b"), "photovoltaic"),
        (re.compile(r"\btextile\b|\bfilature\b|\bconfection\b"), "textile"),
    ]
    for pattern, ptype in explicit:
        if pattern.search(s):
            return ptype

    best_type: Optional[str] = None
    best_score = 0
    for project_type, profile in load_project_profiles().items():
        score = 0
        # Uniquement keywords métier — pas retrieval_keywords (ex. « loi sur l'investissement »).
        for kw in profile.get("keywords", []):
            nk = _normalize(kw)
            if nk in s:
                score += 3
            elif re.search(rf"\b{re.escape(nk)}\b", s):
                score += 2
        if score > best_score:
            best_score = score
            best_type = project_type

    if best_score > 0:
        return best_type

    if re.search(r"prime|valeur ajout", s):
        return None
    return None


def tags_for_comparison_subject(subject: str) -> List[str]:
    """Tags Qdrant attendus pour un sujet de comparaison."""
    ptype = resolve_subject_project_type(subject)
    tags: List[str] = []
    if ptype:
        profile = get_project_profile(ptype) or {}
        tags.extend(profile.get("retrieval_tags") or [])

    s = _normalize(subject)
    if "tourist" in s or "hotel" in s or "hebergement" in s:
        tags.extend(["tourisme", "hotellerie", "loi_investissement", "primes_aides", "exoneration_avantage_fiscal"])
    if "photovolta" in s or "solaire" in s or "renouvelable" in s:
        tags.extend(["environnement_energie", "loi_investissement", "primes_aides", "douane_importation", "exoneration_avantage_fiscal"])
    if "prime" in s or "incitation" in s or "fiscal" in s:
        tags.extend(["primes_aides", "exoneration_avantage_fiscal", "loi_investissement"])
    if "exoneration" in s:
        tags.extend(["exoneration_avantage_fiscal", "primes_aides", "loi_investissement"])
    if "tva" in s or "valeur ajout" in s:
        tags.extend(["exoneration_avantage_fiscal", "primes_aides"])
    if "douane" in s or "import" in s:
        tags.extend(["douane_importation", "exoneration_avantage_fiscal"])
    if re.search(r"personne\s+residente?\b", s) and not re.search(r"non[- ]?resident", s):
        tags.extend(["resident", "definitions"])
    if re.search(r"non[- ]?resident", s):
        tags.extend(["non_resident", "definitions", "resident"])
    if "bancaire" in s or re.search(r"compte\s+bancaire", s):
        tags.extend(["compte_bancaire", "banque", "definitions"])
    if "compte" in s and "devise" in s:
        tags.extend(["compte_devises", "change", "definitions"])

    seen: set = set()
    out: List[str] = []
    for tag in tags:
        if tag and tag not in seen:
            seen.add(tag)
            out.append(tag)
    return out


def keywords_for_comparison_subject(subject: str) -> List[str]:
    ptype = resolve_subject_project_type(subject)
    keywords: List[str] = []
    if ptype:
        profile = get_project_profile(ptype) or {}
        keywords.extend(profile.get("keywords") or [])
        keywords.extend(profile.get("retrieval_keywords") or [])

    s = _normalize(subject)
    if "tourist" in s or "hotel" in s:
        keywords.extend(["tourisme", "hôtel", "hébergement", "touristique", "hôtellerie"])
    if "photovolta" in s or "solaire" in s:
        keywords.extend(["photovoltaïque", "solaire", "énergie renouvelable", "ENR", "renouvelable"])
    if "incitation" in s or "fiscal" in s:
        keywords.extend(["incitation", "exonération", "avantage fiscal", "prime"])
    if "exoneration" in s:
        keywords.extend(["exonération", "exonéré", "avantage fiscal"])
    if "tva" in s or "valeur ajout" in s:
        keywords.extend(["TVA", "taxe sur la valeur ajoutée", "exonération"])
    if "douane" in s:
        keywords.extend(["droits de douane", "douane", "exonération", "importation"])
    if re.search(r"personne\s+residente?\b", s) and not re.search(r"non[- ]?resident", s):
        keywords.extend(["personne résidente", "résident", "définition", "statut"])
    if re.search(r"non[- ]?resident", s):
        keywords.extend(["personne non-résidente", "non-résident", "régime non-résident", "définition"])
    if "bancaire" in s or re.search(r"compte\s+bancaire", s):
        keywords.extend([
            "compte bancaire",
            "établissement bancaire",
            "ouverture de compte bancaire",
            "ouverture d'un compte bancaire",
        ])
    if "compte" in s and "devise" in s:
        keywords.extend([
            "compte en devises",
            "compte en devise",
            "ouverture compte devises",
            "ouverture d'un compte en devises",
            "circulaire BCT",
        ])

    seen: set = set()
    out: List[str] = []
    for kw in keywords:
        nk = _normalize(kw)
        if nk and nk not in seen:
            seen.add(nk)
            out.append(kw)
    return out


def label_for_comparison_subject(subject: str) -> Optional[str]:
    ptype = resolve_subject_project_type(subject)
    if not ptype:
        return None
    profile = get_project_profile(ptype) or {}
    label = (profile.get("label") or "").strip()
    if label:
        return label
    return None


_IRRELEVANT_CHUNK_RE = re.compile(
    r"(?:"
    r"rééchelonn|int[ée]r[êe]ts de retard|relev[ée]s bancaires|"
    r"r[ée]gularisation.{0,40}(?:PME|petites et moyennes)|"
    r"BFPME|banque de financement des petites|"
    r"amnistie|contentieux fiscal|"
    r"sont abrog[ée]es.{0,60}fonds|"
    r"loi n[°o]?\s*60[- ]?19|"
    r"factures et contrats dont le montant d[ée]passe cinq"
    r")",
    re.I,
)


def _chunk_text(chunk: Dict[str, Any]) -> str:
    theme = (chunk.get("theme") or "").strip()
    body = (chunk.get("chunk_text") or chunk.get("full_article_text") or "").strip()
    if theme and body:
        return f"{theme}. {body}"
    return theme or body


def is_irrelevant_comparison_chunk(text: str, *, subject: str = "") -> bool:
    if not (text or "").strip():
        return True
    if _IRRELEVANT_CHUNK_RE.search(text):
        return True
    ptype = resolve_subject_project_type(subject)
    # Variante dominante différente (générique) — hors profils sectoriels
    if subject and not ptype and dominant_topic_mismatch(text, subject):
        return True
    # Objet juridique principal : rejeter mentions incidentes (destination, paiement, …)
    head, modifiers = _head_and_modifiers(subject)
    if (
        subject
        and not ptype
        and head
        and modifiers
        and _is_variant_topic_head(head)
        and not subject_is_primary_legal_object(text, subject)
    ):
        return True
    norm = _normalize(text)
    if ptype == "photovoltaic":
        if not re.search(
            r"photovolta|solaire|renouvelable|[ée]nergie|enr|douane|exon[ée]ration|prime|incitation|"
            r"ma[iî]trise de l[ée]?nergie|[ée]quipement",
            norm,
        ):
            return True
    if ptype == "tourism":
        if not re.search(
            r"tourist|hotel|hotellerie|hebergement|h[ôo]tel|resort|prime|incitation|exon[ée]ration|"
            r"investissement touristique",
            norm,
        ):
            return True
    return False


def _chunk_tag_overlap(chunk: Dict[str, Any], tags: Sequence[str]) -> int:
    chunk_tags = set(chunk.get("tags") or [])
    if not chunk_tags or not tags:
        return 0
    return len(chunk_tags & set(tags))


def _chunk_keyword_hits(text: str, keywords: Sequence[str]) -> int:
    norm = _normalize(text)
    hits = 0
    for kw in keywords:
        nk = _normalize(kw)
        if nk and nk in norm:
            hits += 1
    return hits


def _all_subject_tokens_present(text: str, subject: str) -> bool:
    tokens = _content_tokens(subject)
    if len(tokens) < 2:
        return bool(tokens) and _subject_token_hits(text, subject) > 0
    norm = _normalize(text)
    text_stems = {_stem_token(t) for t in _content_tokens(norm)}
    return all(t in norm or _stem_token(t) in text_stems for t in tokens)


def chunk_relevance_score(
    chunk: Dict[str, Any],
    *,
    subject: str,
    tags: Sequence[str],
    keywords: Sequence[str],
) -> int:
    text = _chunk_text(chunk)
    if is_irrelevant_comparison_chunk(text, subject=subject):
        return -100

    ptype = resolve_subject_project_type(subject)
    kw_hits = _chunk_keyword_hits(text, keywords)
    tag_overlap = _chunk_tag_overlap(chunk, tags)

    if ptype in ("photovoltaic", "tourism") and kw_hits == 0:
        specific = {"environnement_energie", "tourisme", "hotellerie", "dessalement"}
        chunk_tags = set(chunk.get("tags") or [])
        if not (chunk_tags & specific & set(tags)):
            return -100

    token_hits = _subject_token_hits(text, subject)
    rank_score = float(chunk.get("rerank_score") or chunk.get("rrf_score") or 0)

    # Sujet multi-token hors profil : exiger ancre topic, keywords, ou tous les tokens
    head, modifiers = _head_and_modifiers(subject)
    if head and modifiers and not ptype:
        has_anchor = not lacks_subject_topic_anchor(text, subject)
        if not has_anchor and kw_hits == 0 and not _all_subject_tokens_present(text, subject):
            return -100

    # Exiger un signal de sujet réel : tag, keyword, ou chevauchement sujet
    if tag_overlap == 0 and kw_hits == 0 and token_hits == 0:
        return -100

    score = tag_overlap * 15
    score += kw_hits * 8
    score += token_hits * 6
    score += max(1, round(rank_score * 100)) if rank_score > 0 else 0
    return score


def explain_comparison_chunk_decision(
    chunk: Dict[str, Any],
    *,
    subject: str,
) -> Dict[str, Any]:
    """Diagnostic : kept/rejected + motif + contributions de score."""
    tags = tags_for_comparison_subject(subject)
    keywords = keywords_for_comparison_subject(subject)
    text = _chunk_text(chunk)
    kw_hits = _chunk_keyword_hits(text, keywords)
    token_hits = _subject_token_hits(text, subject)
    tag_overlap = _chunk_tag_overlap(chunk, tags)
    rank_score = float(chunk.get("rerank_score") or chunk.get("rrf_score") or 0)
    mismatch = bool(subject and dominant_topic_mismatch(text, subject))
    missing_anchor = bool(subject and lacks_subject_topic_anchor(text, subject))
    role = analyze_subject_legal_role(text, subject)
    score = chunk_relevance_score(chunk, subject=subject, tags=tags, keywords=keywords)

    reason = "kept"
    if not (text or "").strip():
        reason = "empty_text"
    elif _IRRELEVANT_CHUNK_RE.search(text):
        reason = "noise_pattern"
    elif mismatch and not resolve_subject_project_type(subject):
        reason = "dominant_topic_mismatch"
    elif role["applies"] and not role["is_primary_legal_object"]:
        reason = role["relationship"]
    elif score <= 0:
        if missing_anchor and kw_hits == 0 and not _all_subject_tokens_present(text, subject):
            reason = "lacks_subject_topic_anchor"
        elif tag_overlap == 0 and kw_hits == 0 and token_hits == 0:
            reason = "no_subject_signal"
        else:
            reason = "score_non_positive"
    return {
        "kept": score > 0,
        "score": score,
        "reason": reason,
        "kw_hits": kw_hits,
        "token_hits": token_hits,
        "tag_overlap": tag_overlap,
        "rank_score": rank_score,
        "dominant_topic_mismatch": mismatch,
        "lacks_subject_topic_anchor": missing_anchor,
        "primary_legal_object": role["primary_legal_object"],
        "subject_matched": role["subject_matched"],
        "subject_relationship": role["relationship"],
        "theme": (chunk.get("theme") or "")[:120],
        "article_label": chunk.get("article_label") or chunk.get("article") or "",
        "collection": chunk.get("collection") or "",
        "point_id": chunk.get("point_id") or "",
        "why_accepted": (
            "primary legal subject of chunk"
            if score > 0 and role.get("is_primary_legal_object")
            else ""
        ),
    }


def filter_comparison_candidates(
    candidates: List[Dict[str, Any]],
    subject: str,
    *,
    min_keep: int = 3,
) -> List[Dict[str, Any]]:
    """Filtre / reclasse les chunks — topic dominant du sujet, pas un simple mot isolé."""
    tags = tags_for_comparison_subject(subject)
    keywords = keywords_for_comparison_subject(subject)

    scored: List[Tuple[int, Dict[str, Any]]] = []
    for chunk in candidates or []:
        score = chunk_relevance_score(chunk, subject=subject, tags=tags, keywords=keywords)
        if score > 0:
            scored.append((score, chunk))

    scored.sort(key=lambda x: -x[0])
    filtered = [c for _, c in scored]

    if len(filtered) >= min_keep:
        return filtered[:5]

    # Relâchement : mots-clés / tags métier, ou recoupement lexical sujet si pas de profil
    relaxed: List[Tuple[int, Dict[str, Any]]] = []
    for chunk in candidates or []:
        text = _chunk_text(chunk)
        if is_irrelevant_comparison_chunk(text, subject=subject):
            continue
        has_profile_signal = (
            _chunk_keyword_hits(text, keywords) > 0
            or _chunk_tag_overlap(chunk, tags) > 0
        )
        if not has_profile_signal and not tags and not keywords:
            has_profile_signal = _subject_token_hits(text, subject) > 0
        if not has_profile_signal:
            continue
        relaxed.append((chunk_relevance_score(chunk, subject=subject, tags=tags, keywords=keywords), chunk))
    relaxed.sort(key=lambda x: -x[0])
    if relaxed:
        positive = [c for s, c in relaxed if s > 0]
        return (positive or [c for _, c in relaxed])[:5]
    # Dernier recours : top chunks avec objet juridique principal uniquement
    fallback: List[Tuple[float, Dict[str, Any]]] = []
    for chunk in candidates or []:
        text = _chunk_text(chunk)
        if is_irrelevant_comparison_chunk(text, subject=subject):
            continue
        if not subject_is_primary_legal_object(text, subject):
            continue
        rank_score = float(chunk.get("rerank_score") or chunk.get("rrf_score") or 0)
        boost = 0.0
        if _has_canonical_subject_phrase(text, subject):
            boost += 2.0
        boost += 0.1 * _subject_token_hits(text, subject)
        fallback.append((boost + rank_score, chunk))
    fallback.sort(key=lambda x: -x[0])
    return [c for _, c in fallback][:5] if fallback else filtered[:5]


def build_subject_qdrant_filter(tags: Sequence[str]):
    """Filtre Qdrant souple : au moins un tag métier correspondant."""
    if not tags or qm is None:
        return None
    unique = list(dict.fromkeys(tags))[:10]
    return qm.Filter(
        should=[
            qm.FieldCondition(key="tags", match=qm.MatchValue(value=tag))
            for tag in unique
        ],
    )


def is_relevant_comparison_sentence(sentence: str, *, subject: str) -> bool:
    """True seulement si le fait recoupe réellement le sujet demandé.

    Ne jamais accepter par défaut faute d'exclusion.
    """
    if not _is_usable_sentence(sentence):
        return False
    if is_irrelevant_comparison_chunk(sentence, subject=subject):
        return False
    if not subject_is_primary_legal_object(sentence, subject):
        return False

    ptype = resolve_subject_project_type(subject)
    keywords = keywords_for_comparison_subject(subject)
    if _chunk_keyword_hits(sentence, keywords) > 0:
        return True

    # Phrase sujet entière présente dans le fait
    subj_norm = _normalize(subject)
    if len(subj_norm) >= 6 and subj_norm in _normalize(sentence):
        return True

    if _has_canonical_subject_phrase(sentence, subject):
        return True

    if _subject_token_hits(sentence, subject) > 0:
        if not ptype and lacks_subject_topic_anchor(sentence, subject):
            # Modificateur primaire présent, sans variante concurrente
            _head, modifiers = _head_and_modifiers(subject)
            if modifiers:
                primary_stem = _stem_token(modifiers[0])
                stems = {_stem_token(t) for t in _content_tokens(sentence)}
                if primary_stem in stems and not dominant_topic_mismatch(sentence, subject):
                    return True
            return False
        return True

    if ptype in ("photovoltaic", "tourism"):
        return _chunk_keyword_hits(sentence, keywords) > 0
    return False


def _is_usable_sentence(sentence: str) -> bool:
    s = (sentence or "").strip()
    if len(s) < 22 or len(s) > 220:
        return False
    if s.count("(") != s.count(")"):
        return False
    if re.search(r"^(?:et |ou |que |des |du |de la |- )", s, re.I):
        return False
    return True


__all__ = [
    "analyze_subject_legal_role",
    "build_subject_qdrant_filter",
    "chunk_relevance_score",
    "detect_primary_legal_object",
    "dominant_topic_mismatch",
    "explain_comparison_chunk_decision",
    "filter_comparison_candidates",
    "is_irrelevant_comparison_chunk",
    "is_relevant_comparison_sentence",
    "keywords_for_comparison_subject",
    "label_for_comparison_subject",
    "lacks_subject_topic_anchor",
    "resolve_comparison_measure_type",
    "resolve_subject_project_type",
    "filter_legal_facts_by_subject",
    "subject_fact_relevance_score",
    "subject_is_primary_legal_object",
    "tags_for_comparison_subject",
]
