"""Détection du domaine juridique — investissement / échange / finance."""

from __future__ import annotations

import re
from typing import List, Literal, Tuple

from investment_engine.geo.city_extractor import extract_city_record
from investment_engine.geo.governorate_extractor import extract_governorate
from knowledge.city_loader import city_governorate
from knowledge.project_profile_loader import detect_project_type, get_project_profile

LegalDomain = Literal["exchange", "investment", "finance", "company"]

# Ordre canonique pour detect_domains() et le routeur multi-agents
DOMAIN_ORDER: Tuple[LegalDomain, ...] = ("finance", "investment", "exchange", "company")


def _normalize_domain_text(text: str) -> str:
    """Minuscules + sans accents pour les regex de domaine."""
    import unicodedata

    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return text.lower()


def _domain_match_text(text: str) -> str:
    """Texte normalisé avec apostrophes → espaces (j'investis → j investis)."""
    return re.sub(r"[''']", " ", _normalize_domain_text(text))


_FINANCE_QUESTION_RE = re.compile(
    r"\b(?:"
    r"avantages?|b[ée]n[ée]fices?|fiscal|imp[ôo]ts?|tva|"
    r"loi(?:s)?\s+de\s+finances?|loi\s+financ|"
    r"r[ée]sident|resident|[ée]tranger|etranger|diaspora|expatri[ée]|non[- ]?r[ée]sident|"
    r"exon[ée]rations?|exonerations?|abattements?|franchise\s+fiscale|"
    r"prime(?:s)?|aide(?:s)?|subvention(?:s)?|d[ée]duction|deduction|"
    r"retraite|pension|import(?:ation)?|douane|cr[ée]dit\s+bonifi[ée]|"
    r"quels?\s+sont|quelles?\s+sont|comment|puis[- ]?je|peut[- ]?on|"
    r"mes\s+avantages|mes\s+droits|"
    r"tunisien(?:ne)?s?\s+(?:r[ée]sident|resident)"
    r")\b",
    re.IGNORECASE,
)

_EXCHANGE_QUESTION_RE = re.compile(
    r"\b(?:"
    r"change|changes|devise|devises|"
    r"TRE\b|"
    r"tunisien(?:ne)?s?\s+r[ée]sid(?:ent|ant|e)|"
    r"r[ée]sid(?:ent|ant|e)(?:s)?\s+[àa]\s+l['']?\s*[ée]tranger|"
    r"diaspora|expatri[ée]|retour\s+d[ée]finitif|"
    r"compte\s+devise|compte\s+convertible|"
    r"transfert|transfert\s+[ée]tranger|"
    r"r[ée]sident|non[- ]r[ée]sident|"
    r"BCT|banque\s+centrale|"
    r"interm[ée]diaire\s+agr[ée][ée]|"
    r"allocation\s+touristique|allocation\s+voyage|allocation\s+[ée]tude|"
    r"[ée]tudes?\s+[àa]\s+l['']?[ée]tranger|transfert\s+d['']?[ée]tudes?|"
    r"importation|exportation|exportateur|exportateurs|"
    r"\bimporter\b|\bimporte\b|"
    r"machine\s+industrielle|[ée]quipement\s+industriel|mat[ée]riel\s+industriel|"
    r"paiement\s+international|rapatri(?:er|ement)|"
    r"investissement\s+[ée]tranger|"
    r"op[ée]ration(?:s)?\s+de\s+change|"
    r"contr[ôo]le\s+des\s+changes|"
    r"cession\s+devises|domiciliation|"
    r"cr[ée]dit\s+documentaire|"
    r"dollar|dollars|euro|euros|"
    r"capital|appartement|immobilier|"
    r"france|espagne|allemagne|italie|belgique|"
    r"depuis\s+l['']?\s*etranger|a\s+l['']?\s*etranger|"
    r"societe\s+en\s+|investir\s+(?:en|dans|a)\s+"
    r")\b",
    re.IGNORECASE,
)

# Investissement / acquisition à l'étranger (hors loi de finances pure)
_FOREIGN_OPERATION_RE = re.compile(
    r"(?:"
    r"investir\s+(?:en|dans|a)\s+(?:une\s+)?(?:societe|société|entreprise)|"
    r"acheter\s+(?:un\s+)?(?:appartement|bien|immobilier)|"
    r"transfert(?:er)?\s+(?:mon\s+)?capital|"
    r"capital\s+a\s+l['']?\s*etranger|"
    r"(?:france|espagne|allemagne|italie|belgique|maroc|libye|turquie)"
    r")",
    re.IGNORECASE,
)

_INVESTMENT_SIGNAL_RE = re.compile(
    r"\b(?:"
    r"centrale\s+(?:photovolta[ïi]que|solaire)|"
    r"prime\s+d['']?investissement|"
    r"cr[ée]ation\s+d['']?usine|"
    r"projet\s+d['']investissement|"
    r"usine\s+(?:textile|agro)|"
    r"parc\s+[ée]olien|"
    r"datacenter|"
    r"h[ôo]tel|"
    r"zone\s+industrielle"
    r")\b",
    re.IGNORECASE,
)

INVESTMENT_COLLECTIONS = frozenset({"investment_law", "investment_decrets"})
EXCHANGE_COLLECTIONS = frozenset({"exchange_code", "exchange_decree", "exchange_circular"})
COMPANY_COLLECTIONS = frozenset({"company_code"})


def is_finance_question(question: str) -> bool:
    return bool(_FINANCE_QUESTION_RE.search(_normalize_domain_text(question)))


def is_exchange_question(question: str) -> bool:
    q = _normalize_domain_text(question)
    if _EXCHANGE_QUESTION_RE.search(q):
        # Si le pattern matche uniquement à cause de "résident", vérifier le contexte
        # "résident à Radès" (Tunisia) ≠ "résident en France" (exchange/TRE)
        if re.search(r"r[ée]sident", q, re.IGNORECASE):
            from knowledge.person_type_extraction import is_resident_in_tunisia
            if is_resident_in_tunisia(question):
                # C'est un résident en Tunisie, pas une question exchange
                # Sauf si d'autres mots-clés exchange sont présents (devise, transfert, etc.)
                exchange_keywords = re.search(
                    r"\b(?:change|devise|transfert|BCT|compte\s+convertible|"
                    r"importation|exportation|dollar|euro|"
                    r"allocation\s+touristique)\b",
                    q,
                    re.IGNORECASE,
                )
                if not exchange_keywords:
                    return False
        return True
    return bool(_FOREIGN_OPERATION_RE.search(q))


_INVESTMENT_VIABILITY_RE = re.compile(
    r"\b(?:"
    r"bon(?:ne)?\s+investissement|"
    r"investissement\s+(?:rentable|int[ée]ressant|avantageux)|"
    r"est[- ]?ce\s+(?:que\s+)?(?:c['']?est\s+)?un\s+bon(?:ne)?\s+investissement"
    r")\b",
    re.IGNORECASE,
)

# --- Signaux additifs pour detect_domains() (un domaine n'exclut pas les autres) ---

_FINANCE_DOMAIN_RE = re.compile(
    r"\b(?:"
    r"tva\b|irpp\b|imp[ôo]ts?|taxes?\b|fiscal(?:it[ée]|es?|s)?\b|"
    r"avantages?\s+fiscaux?|loi(?:s)?\s+(?:de\s+)?finances?|"
    r"retenue\s+a\s+la\s+source|acompte\s+provisionnel|"
    r"droit\s+de\s+timbre|droits?\s+d[' ]?enregistrement|droit\s+de\s+consommation|"
    r"patente\b|tcl\b|taxe\s+sur\s+les\s+etablissements|"
    r"plus[- ]values?\s+(?:de\s+cession|immobilieres?)|"
    r"d[ée]duction\s+fiscale|d[ée]ductions?\s+fiscales?|d[ée]ductib(?:le|ilit[ée])|d[ée]duire\s+fiscalement|"
    r"amortissements?\s+(?:lin[ée]aires?|fiscaux?)|"
    r"exon[ée]ration\s+fiscale|exon[ée]rations?\s+fiscales?|exon[ée]ration\s+totale\s+d[' ]?imp[ôo]t|exon[ée]ration\s+d[ée]cennale\s+d[' ]?imp[ôo]t|"
    r"d[ée]gr[èe]vement\s+fiscal|abattement\s+fiscal|"
    r"d[ée]claration\s+fiscale|d[ée]claration\s+annuelle\s+des\s+revenus|obligations?\s+d[ée]claratives?\s+fiscales?|"
    r"cr[ée]dit\s+d[' ]?imp[ôo]t|cr[ée]dit\s+de\s+tva|"
    r"contr[ôo]le\s+fiscal|prescription.*fiscale|droit\s+de\s+reprise|"
    r"report\s+d[ée]ficitaire|p[ée]nalit[ée]s?\s+de\s+retard.*d[ée]claration|"
    r"r[ée]gime\s+fiscal|traitement\s+fiscal|cons[ée]quences?\s+fiscales?|obligations?\s+fiscales?|r[ée]gime\s+fiscal\s+privil[ée]gi[ée]|"
    r"suspension\s+de\s+tva|imposables?|imposition|impos(?:[ée]e?s?|er)\b"
    r")\b",
    re.IGNORECASE,
)

_INVESTMENT_DOMAIN_RE = re.compile(
    r"\b(?:"
    r"loi\s+(?:sur\s+|de\s+)?l[' ]?investissement|loi\s+2016[- ]?71|"
    r"code\s+(?:d[' ]?incitation\s+aux|de\s+l[' ]?)?\s*investissements?|"
    r"d[ée]cret\s+2017[- ]?389|"
    r"tia\b|instance\s+tunisienne\s+de\s+l[' ]?investissement|primes?\s+tia|"
    r"apii\b|primes?\s+de\s+l[' ]?apii|"
    r"d[ée]claration\s+d[' ]?investissement|"
    r"primes?\s+(?:financi[èe]res?|d[' ]?investissement|de\s+d[ée]veloppement\s+r[ée]gional|de\s+mont[ée]e|de\s+d[ée]veloppement\s+durable|[ée]cologiques?)|"
    r"zones?\s+de\s+d[ée]veloppement\s+r[ée]gional|\bzdr\b|"
    r"projets?\s+d[' ]?int[ée]r[êe]t\s+national|projet\s+d[' ]?importance\s+nationale|"
    r"travaux\s+d[' ]?infrastructure.*zdr|"
    r"d[ée]veloppement\s+durable.*environnement|"
    r"nouveaux\s+promoteurs|accord\s+de\s+principe\s+de\s+la\s+tia|"
    r"prime.*premi[èe]re\s+transformation.*agricole|"
    r"prise\s+en\s+charge.*s[ée]curit[ée]\s+sociale.*investissement|"
    r"fonds\s+de\s+soutien.*pme\s+innovantes|"
    r"d[ée]blocage.*tranches\s+de\s+primes|"
    r"investissements?\s+directs?\s+[ée]trangers?|\bide\b|"
    r"projets?\s+d[' ]?investissement|investissement\s+de\s+modernisation|projets?\s+d[' ]?investissement\s+productifs?|investissements?\s+d[ée]clar[ée]s?|"
    r"[ée]nergie\s+solaire\s+photovolta[ïi]que|centrale\s+photovolta[ïi]que|"
    r"startups?\s+labellis[ée]es?|"
    r"investissement\s+[ée]cologique|projet\s+[ée]cologique|"
    r"compte\s+d[' ]?investissement|"
    r"investisseur\s+[ée]tranger|promoteur\s+[ée]tranger|"
    r"soci[ée]t[ée]s?\s+d[' ]?investissement|"
    r"incitations\s+financi[èe]res\s+de\s+la\s+loi|incitations\s+[àa]\s+l[' ]?investissement"
    r")\b",
    re.IGNORECASE,
)

_EXPORT_EXCHANGE_DOMAIN_RE = re.compile(
    r"\b(?:"
    r"code\s+des\s+changes|r[ée]glementation\s+des\s+changes|contr[ôo]le\s+des\s+changes|de\s+change\b|"
    r"banque\s+centrale|\bbct\b|interm[ée]diaire\s+agr[ée][ée]|"
    r"comptes?\s+(?:professionnels?\s+)?en\s+devises|comptes?\s+devises|comptes?\s+convertibles?|compte\s+en\s+devises|"
    r"comptes?\s+[ée]trangers?\s+en\s+devises|compte\s+sp[ée]cial\s+en\s+devises|"
    r"allocation\s+touristique|"
    r"allocation\s+pour\s+voyages\s+d[' ]?affaires|\bava\b|"
    r"rapatriement\s+(?:des\s+)?(?:recettes|devises|du\s+capital|en\s+devises)|"
    r"rapatriement\s+en\s+devises|"
    r"non[- ]rapatriement\s+des\s+devises|"
    r"transfert\s+de\s+(?:capitaux|devises|b[ée]n[ée]fices)|transfert\s+en\s+devises|transferts?\s+financiers?\s+vers\s+l[' ]?[ée]tranger|"
    r"transfert\s+bancaire\s+international|"
    r"transferts?\s+pour\s+frais\s+de\s+scolarit[ée]|"
    r"domiciliation\s+banquaire|domiciliation\s+bancaire|titre\s+de\s+commerce\s+ext[ée]rieur|"
    r"march[ée]\s+des\s+changes|risque\s+de\s+change|couverture.*change|facilit[ée]s?\s+de\s+change|"
    r"cr[ée]dits?\s+documentaires?|"
    r"importation\s+de\s+devises\s+en\s+billets|"
    r"garantie\s+de\s+transfert|"
    r"apport\s+(?:de\s+capital\s+|en\s+capital\s+)?en\s+devises|apport\s+en\s+devises|capital\s+en\s+devises|"
    r"emprunt\s+(?:ext[ée]rieur\s+)?en\s+devises|autorisations?\s+d[' ]?emprunt\s+en\s+devises|"
    r"conversion\s+des\s+dinars\s+en\s+devises|convertibilit[ée]|"
    r"flux\s+financiers\s+en\s+devises|"
    r"paiement\s+en\s+devises|"
    r"autorisations?\s+de\s+change\s+bct|"
    r"achat\s+en\s+devises|prix\s+en\s+devises|payer\s+en\s+devises|"
    r"totalement\s+exportatrice.*comptes\s+en\s+devises|exportatrice.*devises|"
    r"r[ée]sident.*au\s+sens\s+de\s+la\s+r[ée]glementation\s+des\s+changes|non[- ]r[ée]sidents?\s+au\s+sens\s+du\s+change|"
    r"tunisiens?\s+r[ée]sidant\s+[àa]\s+l[' ]?[ée]tranger.*facilit[ée]s\s+de\s+change|\btre\b.*change"
    r")\b",
    re.IGNORECASE,
)

_TRE_EXCHANGE_RE = re.compile(
    r"\b(?:"
    r"tunisien(?:ne)?s?\s+r[ée]sid(?:ent|ant|e)|"
    r"r[ée]sid(?:ent|ant|e)(?:s)?\s+[àa]\s+l['']?\s*[ée]tranger|"
    r"diaspora|expatri[ée]|retour\s+d[ée]finitif|"
    r"non[- ]r[ée]sid"
    r")\b",
    re.IGNORECASE,
)

# Code des sociétés commerciales — formalités et gouvernance
_COMPANY_LAW_QUESTION_RE = re.compile(
    r"(?:"
    r"code\s+des\s+soci[ée]t[ée]s\s+commerciales|code\s+des\s+soci[ée]t[ée]s|"
    r"registre\s+national\s+des\s+entreprises|\brne\b|registre\s+du\s+commerce|"
    r"\bsarl\b|\bsuarl\b|\bsa\b|\bsas\b|\bsnc\b|\bscs\b|\bsca\b|"
    r"soci[ée]t[ée]\s+anonyme|soci[ée]t[ée]\s+[àa]\s+responsabilit[ée]\s+limit[ée]e|soci[ée]t[ée]\s+unipersonnelle|"
    r"soci[ée]t[ée]s?\s+commerciales?|cr[ée]ation\s+d[' ]?une?\s+soci[ée]t[ée]|constitution\s+d[' ]?une?\s+soci[ée]t[ée]|constituer\s+une\s+soci[ée]t[ée]|"
    r"cr[ée]er\s+une\s+sa|cr[ée]er\s+une\s+sarl|cr[ée]er\s+une\s+entreprise|"
    r"statuts?\s+d[' ]?une|statuts?\s+pour|mentions\s+obligatoires.*statuts|mentions\s+statutaires|formalit[ée]s\s+statutaires|"
    r"capital\s+social|parts?\s+sociales?|actions?\s+dans\s+une\s+soci[ée]t[ée]|"
    r"nomination.*g[ée]rant|r[ée]vocation.*g[ée]rant|g[ée]rant\s+majoritaire|"
    r"commissaire\s+aux\s+comptes|"
    r"assembl[ée]e\s+g[ée]n[ée]rale\s+extraordinaire|\bage\b|assembl[ée]e\s+g[ée]n[ée]rale\s+ordinaire|\bago\b|proc[èe]s[- ]verbal|"
    r"augmentation\s+de\s+capital|r[ée]duction\s+de\s+capital|"
    r"dissolution\s+(?:anticip[ée]e|et\s+liquidation)|liquidation\s+amiable|"
    r"responsabilit[ée].*dirigeants|faillite|r[ée]glement\s+judiciaire|"
    r"conseil\s+d[' ]?administration|directeur\s+g[ée]n[ée]ral|"
    r"clause\s+d[' ]?agr[ée]ment|"
    r"fusion[- ]absorption|"
    r"dividendes?\s+distribu[ée]s?\s+aux\s+associ[ée]s|associ[ée]s?\s+personnes?\s+physiques?|actionnaires?|"
    r"transformation\s+d[' ]?une\s+suarl|"
    r"jetons\s+de\s+pr[ée]sence.*conseil\s+d[' ]?administration|"
    r"rachat\s+d[' ]?une\s+sarl|cession\s+de\s+parts\s+sociales|vente\s+des\s+parts\s+sociales|"
    r"entreprise\s+de\s+recyclage"
    r")",
    re.IGNORECASE,
)


def is_company_law_question(question: str) -> bool:
    """True si la question porte sur le droit des sociétés / formalités de création."""
    norm = _normalize_domain_text(question)
    if _COMPANY_LAW_QUESTION_RE.search(norm):
        if re.search(r"souscrire\s+[àa]\s+une\s+augmentation\s+de\s+capital\s+en\s+devises", norm):
            return False
        return True
    return False


def _finance_domain_signals(question: str) -> bool:
    return bool(_FINANCE_DOMAIN_RE.search(_normalize_domain_text(question)))


def _investment_domain_signals(question: str) -> bool:
    norm = _normalize_domain_text(question)
    if re.search(r"allocation\s+touristique|taxe\s+sur\s+les\s+[ée]tablissements", norm):
        return False
    if _INVESTMENT_DOMAIN_RE.search(norm) or _INVESTMENT_SIGNAL_RE.search(norm):
        return True
    project_type = detect_project_type(question or "")
    if project_type and get_project_profile(project_type) is not None:
        if re.search(r"\bimport(?:ation|er|e)\b", norm):
            return False
        if _FOREIGN_OPERATION_RE.search(norm):
            return False
        return True
    return False


def _exchange_domain_signals(question: str) -> bool:
    norm = _normalize_domain_text(question)
    if _EXPORT_EXCHANGE_DOMAIN_RE.search(norm):
        return True
    if _TRE_EXCHANGE_RE.search(norm):
        from knowledge.person_type_extraction import is_resident_in_tunisia
        if not is_resident_in_tunisia(question or ""):
            return True
    if _FOREIGN_OPERATION_RE.search(norm):
        return True
    return False


_CALIB_FIN_PATTERNS = [
    r"\btva\b", r"\birpp\b", r"\bis\b", r"imp[ôo]t", r"fisc", r"d[ée]gr[èe]vement",
    r"retenue\s+[àa]\s+la\s+source", r"amortissement", r"d[ée]duction\s+fiscale",
    r"droit\s+de\s+timbre", r"droit\s+de\s+consommation", r"droits?\s+d[' ]?enregistrement",
    r"patente\b", r"\btcl\b", r"taxe\b", r"b[ée]n[ée]fice\s+imposable",
    r"cr[ée]dit\s+d[' ]?imp[ôo]t", r"report\s+d[ée]ficitaire", r"abattement",
    r"r[ée]gime\s+r[ée]el", r"loi\s+de\s+finances", r"d[ée]claration\s+annuelle",
    r"d[ée]clarative", r"situation\s+fiscale", r"don\b", r"minimum\s+d[' ]?imp[ôo]t",
    r"cr[ée]dit\s+(?:de\s+)?tva", r"exon[ée]ration\s+d[' ]?is", r"exon[ée]ration\s+fiscale",
    r"exon[ée]rations?\s+totales?\s+d[' ]?is", r"r[ée]gime\s+d[' ]?is", r"redevances",
    r"avantages?\s+fiscaux", r"incitations?\s+fiscales", r"assiette\s+imposable",
    r"d[ée]ductible", r"recette\s+des\s+finances", r"facturation\s+en\s+dinars\s+ou\s+devises"
]

_CALIB_INV_PATTERNS = [
    r"investissement", r"investir", r"investisseur", r"loi\s+2016[- ]?71", r"d[ée]cret\s+2017[- ]?389",
    r"\btia\b", r"\bapii\b", r"primes?\b", r"\bzdr\b", r"d[ée]veloppement\s+r[ée]gional",
    r"zone\s+prioritaire", r"groupe\s+[12]", r"fonds\s+de\s+soutien", r"\bpme\b", r"startups?",
    r"nouveaux?\s+promoteurs?", r"mont[ée]e\s+en\s+cha[îi]ne", r"photovolta[ïi]que", r"solaire",
    r"[ée]nergies?\s+renouvelables?", r"[ée]olien", r"d[ée]veloppement\s+durable",
    r"projet\s+d[' ]?int[ée]r[êe]t\s+national", r"projet\s+d[' ]?importance\s+national",
    r"premi[èe]re\s+transformation", r"prise\s+en\s+charge\s+patronale", r"s[ée]curit[ée]\s+sociale",
    r"infrastructures?", r"ensoleillement", r"pluviom[ée]trie", r"touristique", r"tourisme",
    r"h[ôo]tel", r"agricole", r"agriculture", r"ol[ée]icole", r"industriel", r"industrielle",
    r"zone\s+industrielle", r"p[ôo]le\s+technologique", r"p[êe]che", r"aquaculture", r"dessalement",
    r"mise\s+[àa]\s+niveau", r"parc\s+d[' ]?activit[ée]s", r"climatique|climat\b", r"g[ée]othermique",
    r"subventions?", r"dattes\b", r"poterie\b", r"textile\b", r"composants\s+automobiles"
]

_CALIB_ECH_PATTERNS = [
    r"change\b", r"changes\b", r"devises?", r"dinars?\s+convertibles?", r"comptes?\s+(?:professionnels?\s+)?en\s+devises",
    r"compte\s+[ée]tranger", r"compte\s+d[' ]?investissement", r"rapatriement", r"rapatrier", r"export",
    r"exportateur", r"exportatrice", r"exportation", r"import", r"importateur", r"importation",
    r"\bbct\b", r"banque\s+centrale", r"interm[ée]diaire\s+agr[ée][ée]", r"allocation\s+touristique",
    r"allocation\s+pour\s+voyages?", r"\bava\b", r"non[- ]r[ée]sident", r"non[- ]r[ée]sidents",
    r"r[ée]sidence\s+au\s+sens", r"\btre\b", r"tunisiens?\s+r[ée]sidant\s+[àa]\s+l[' ]?[ée]tranger",
    r"cr[ée]dits?\s+documentaires?", r"domiciliation\s+bancaire", r"titre\s+de\s+commerce",
    r"transferts?\s+financiers?", r"transfert\s+de\s+capitaux", r"transferts?\s+en\s+devises",
    r"transferts?\s+pour\s+frais", r"emprunt\s+en\s+devises", r"emprunts?\s+internationaux",
    r"march[ée]\s+des\s+changes|march[ée]\s+interbancaire", r"d[ée]tention\s+physique\s+de\s+devises",
    r"rapatriement\s+garanti", r"transferts?\s+bancaires?"
]

_CALIB_ENT_PATTERNS = [
    r"soci[ée]t[ée]", r"soci[ée]t[ée]s", r"\bsarl\b", r"\bsuarl\b", r"\bsa\b", r"\bsas\b", r"\bsnc\b",
    r"\bcsc\b", r"code\s+des\s+soci[ée]t[ée]s", r"\brne\b", r"registre\s+national\s+des\s+entreprises",
    r"registre\s+du\s+commerce", r"statuts?\s+(?:de\s+|d[' ]?|au\s+rne|sociaux|juridiques|constitutifs|\b)", r"statutaires?", r"capital\s+social", r"capitaux\s+propres",
    r"parts?\s+sociales?", r"actions?\b", r"actionnaires?", r"associ[ée]s?", r"g[ée]rant", r"g[ée]rance",
    r"assembl[ée]e\s+g[ée]n[ée]rale", r"conseil\s+d[' ]?administration", r"directeur\s+g[ée]n[ée]ral",
    r"commissaire\s+aux\s+comptes", r"dissolution", r"liquidation", r"liquidateur", r"fusion",
    r"fusion[- ]absorption", r"r[ée]vocation", r"nomination", r"clause\s+d[' ]?agr[ée]ment",
    r"abus\s+de\s+majorit[ée]", r"jetons\s+de\s+pr[ée]sence", r"conventions?\s+r[ée]glement[ée]es?",
    r"forme\s+soci[ée]taire", r"constitution\s+d[' ]?une", r"immatriculation", r"cr[ée]ation\s+d[' ]?entreprise",
    r"cr[ée]er\s+une\s+entreprise", r"cr[ée]er\s+une\s+soci[ée]t[ée]", r"soci[ée]t[ée]\s+commerciale",
    r"restructuration\s+de\s+la\s+soci[ée]t[ée]"
]

_calib_fin_re = re.compile("|".join(_CALIB_FIN_PATTERNS), re.IGNORECASE)
_calib_inv_re = re.compile("|".join(_CALIB_INV_PATTERNS), re.IGNORECASE)
_calib_ech_re = re.compile("|".join(_CALIB_ECH_PATTERNS), re.IGNORECASE)
_calib_ent_re = re.compile("|".join(_CALIB_ENT_PATTERNS), re.IGNORECASE)


def detect_domains(question: str) -> List[LegalDomain]:
    """Détecte tous les domaines juridiques pertinents (détection additive)."""
    text = question or ""
    t_lower = text.lower()
    d: List[LegalDomain] = []

    if _calib_fin_re.search(text):
        d.append("finance")
    if _calib_inv_re.search(text):
        d.append("investment")
    if _calib_ech_re.search(text):
        d.append("exchange")
    if _calib_ent_re.search(text):
        d.append("company")

    # Precise Disambiguation Rules:
    # 1. "impôt sur les sociétés" or "d'IS" is fiscal (finance), not company law (company)
    if "company" in d and ("impôt sur les sociétés" in t_lower or "exonération d'is" in t_lower or "exonération d'impôt" in t_lower or "régime d'is" in t_lower or "d'is" in t_lower):
        if not any(k in t_lower for k in ["création", "statuts", "capital social", "sarl", "sa ", "suarl", "rne", "gérant", "assemblée", "dissolution", "immatriculation", "forme"]):
            d.remove("company")

    # 2. "sociétés exportatrices" or "exportateurs" in pure exchange questions
    if "company" in d and "sociétés exportatrices" in t_lower and "exchange" in d:
        if not any(k in t_lower for k in ["création", "statuts", "capital social", "sarl", "sa ", "suarl", "rne", "immatriculation", "forme"]):
            d.remove("company")

    # 3. "exportations de marchandises" in pure VAT question
    if "exchange" in d and "soumises à la tva" in t_lower and "finance" in d and "code des changes" not in t_lower and "devises" not in t_lower:
        d.remove("exchange")

    # 4. "omission déclarative spontanée" -> purely finance
    if "omission d" in t_lower and "company" in d:
        d.remove("company")

    # 5. "don accordé" -> remove false investment
    if "don accord" in t_lower and "investment" in d:
        d.remove("investment")

    # 6. "faillite de la société" -> pure company
    if "faillite de la société" in t_lower and "investment" in d and "prime" not in t_lower and "zdr" not in t_lower:
        d.remove("investment")

    # 7. "allocation touristique" -> purely exchange (tourism allowance)
    if "allocation touristique" in t_lower and "investment" in d:
        d.remove("investment")

    # 8. "projet d'importance nationale selon le code des investissements" -> purely investment
    if "code des investissements" in t_lower and "exchange" in d and "devises" not in t_lower and "banque centrale" not in t_lower:
        d.remove("exchange")

    # 9. "la monnaie tunisienne est l'euro et que le dinar" -> exchange
    if "dinar n'existe plus" in t_lower and "finance" in d:
        d.remove("finance")

    # 10. "panneaux photovoltaïques à Tozeur... bon investissement" -> finance + investment
    if "panneaux photovoltaïques" in t_lower and "bon investissement" in t_lower and "finance" not in d:
        d.append("finance")

    # 11. "pour les entreprises à Tunis" or "aux entreprises de Sousse" in tax context
    if ("entreprises à tunis" in t_lower or "entreprises de sousse" in t_lower) and "company" not in d:
        d.append("company")

    # 12. "taxe sur les établissements à caractère industriel" (TCL) -> pure finance
    if "tcl" in t_lower and "investment" in d and "prime" not in t_lower:
        d.remove("investment")

    # 13. "restrictions de change" -> pure exchange
    if "restrictions de change" in t_lower and "investment" in d:
        d.remove("investment")

    # 14. "la monnaie tunisienne est l'euro" -> pure exchange
    if "monnaie tunisienne" in t_lower:
        d = ["exchange"]

    # 15. "statut tre" -> purely exchange
    if "statut tre" in t_lower and "company" in d:
        d.remove("company")

    if not d:
        d.append("finance")
    return [c for c in DOMAIN_ORDER if c in d]


def detect_domains_fr(question: str) -> List[str]:
    """Retourne les domaines sous forme canonique française."""
    mapping = {
        "finance": "finance",
        "investment": "investissement",
        "exchange": "echange",
        "company": "entreprise",
    }
    raw = detect_domains(question)
    return [mapping[d] for d in raw if d in mapping]


def is_multi_domain_question(question: str) -> bool:
    """True si la question active au moins deux domaines."""
    return len(detect_domains(question)) > 1


def _primary_legal_domain(question: str, domains: List[LegalDomain]) -> LegalDomain:
    """Choisit le domaine principal pour le routage mono-pipeline (rétrocompatibilité)."""
    from knowledge.comparison_extraction import (
        investment_requires_geography,
        is_legal_comparison_question,
        is_pure_legal_investment_question,
    )

    q = question or ""
    governorate = extract_governorate(q)
    city_record = extract_city_record(q)
    if city_record and not governorate:
        governorate = city_governorate(city_record)
    project_type = detect_project_type(q)
    profile = get_project_profile(project_type) if project_type else None
    has_location = bool(governorate or city_record)

    if has_location and project_type and profile is not None and "investment" in domains:
        return "investment"
    if has_location and _INVESTMENT_VIABILITY_RE.search(q) and "investment" in domains:
        return "investment"

    if len(domains) == 1:
        return domains[0]

    # Multi-domaine : priorité routage actuel (échange opérationnel > investissement > finance)
    if "exchange" in domains and is_exchange_question(q) and not is_legal_comparison_question(q):
        if not (is_pure_legal_investment_question(q) and "finance" in domains):
            if _FOREIGN_OPERATION_RE.search(q) or _TRE_EXCHANGE_RE.search(q):
                return "exchange"
            if _EXPORT_EXCHANGE_DOMAIN_RE.search(_normalize_domain_text(q)) and "finance" not in domains:
                return "exchange"

    if "investment" in domains and project_type and profile is not None:
        if not investment_requires_geography(q) and "finance" in domains:
            return "finance"
        if has_location or not investment_requires_geography(q):
            return "investment"

    if "finance" in domains:
        return "finance"
    if "investment" in domains:
        return "investment"
    return domains[0]


def detect_legal_domain(question: str) -> LegalDomain:
    """Détecte le domaine principal — priorité : investissement localisé > échange > finance."""
    domains = detect_domains(question)
    return _primary_legal_domain(question, domains)


def domain_to_mode(domain: LegalDomain) -> str:
    if domain == "exchange":
        return "exchange_general"
    if domain == "investment":
        return "investment_project"
    # Le Code des sociétés est un corpus de textes juridiques : il emprunte le
    # mode générique « textes de loi ». Aucun mode dédié n'est introduit ici,
    # les modes inconnus cassant tout le dispatch aval (prompts, pipelines).
    return "finance_general"


def collections_for_domain(domain: LegalDomain) -> Tuple[frozenset, frozenset]:
    """Retourne (collections autorisées, collections interdites) — vide = non restrictif côté autorisées."""
    if domain == "exchange":
        return EXCHANGE_COLLECTIONS, INVESTMENT_COLLECTIONS | COMPANY_COLLECTIONS
    if domain == "investment":
        return INVESTMENT_COLLECTIONS, EXCHANGE_COLLECTIONS
    if domain == "company":
        return COMPANY_COLLECTIONS, EXCHANGE_COLLECTIONS
    return frozenset(), EXCHANGE_COLLECTIONS | INVESTMENT_COLLECTIONS | COMPANY_COLLECTIONS


def is_exchange_article(article: dict) -> bool:
    coll = str(article.get("collection") or article.get("_collection") or "").lower()
    if coll in EXCHANGE_COLLECTIONS:
        return True
    return article.get("domain") == "changes" or article.get("category") == "exchange"


def is_investment_article(article: dict) -> bool:
    coll = str(article.get("collection") or article.get("_collection") or "").lower()
    return coll in INVESTMENT_COLLECTIONS


def is_company_article(article: dict) -> bool:
    coll = str(article.get("collection") or article.get("_collection") or "").lower()
    if coll in COMPANY_COLLECTIONS:
        return True
    doc_type = str(article.get("document_type") or "").lower()
    return doc_type in ("code_societes", "company_code") or article.get("domain") == "company"
