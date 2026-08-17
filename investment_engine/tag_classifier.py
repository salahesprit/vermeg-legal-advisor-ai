"""Extraction et classification des tags par domaine juridique.

Permet d'associer précisément chaque élément / concept juridique à son domaine
d'appartenance (finance, investissement, echange, entreprise) pour le RAG juridique.
"""

from __future__ import annotations

import re
from typing import Dict, List, Set

# Taxonomie et motifs regex par domaine officiel
DOMAIN_TAG_PATTERNS: Dict[str, Dict[str, List[str]]] = {
    "finance": {
        "vat": [
            r"\btva\b",
            r"taxe\s+sur\s+la\s+valeur\s+ajout[ée]e",
        ],
        "income_tax": [
            r"\birpp\b",
            r"imp[ôo]t\s+sur\s+le\s+revenu",
            r"bar[èe]me\s+progressif",
            r"honoraires",
            r"retenue\s+[àa]\s+la\s+source",
            r"d[ée]claration\s+annuelle\s+des\s+revenus",
            r"dividendes",
        ],
        "corporate_tax": [
            r"imp[ôo]t\s+sur\s+les\s+soci[ée]t[ée]s",
            r"acompte\s+provisionnel",
            r"personne\s+morale",
            r"taux\s+d[' ]?imposition\s+r[ée]duit",
            r"report\s+d[ée]ficitaire",
            r"minimum\s+d[' ]?imp[ôo]t",
            r"obligations\s+fiscales\s+[àa]\s+l[' ]?is",
            r"l[' ]?is\b",
            r"taux\s+de\s+retenue\s+[àa]\s+la\s+source\s+fiscale",
            r"non[- ]paiement\s+total\s+des\s+imp[ôo]ts",
            r"exon[ée]ration\s+d[' ]?imp[ôo]t\s+sur\s+les\s+soci[ée]t[ée]s",
        ],
        "customs": [
            r"droit\s+de\s+timbre",
            r"droit\s+de\s+consommation",
            r"\btcl\b",
            r"taxe\s+sur\s+les\s+[ée]tablissements",
            r"droits?\s+d[' ]?enregistrement",
            r"incitations?\s+fiscales\s+et\s+douani[èe]res",
        ],
        "tax_credit": [
            r"d[ée]ductibilit[ée]\s+de\s+la\s+tva",
            r"remboursement\s+du\s+cr[ée]dit",
            r"d[ée]duction\s+fiscale",
            r"amortissements?\s+lin[ée]aires?",
            r"report\s+d[ée]ficitaire",
        ],
        "reduction": [
            r"abattement\s+fiscal",
            r"taux\s+d[' ]?imposition\s+r[ée]duit",
            r"dons\s+accord[ée]s\s+aux\s+œuvres",
        ],
        "exoneration": [
            r"exon[ée]rations?\s+fiscales?",
            r"exon[ée]rations?\s+d[' ]?imp[ôo]t",
            r"exon[ée]ration\s+d[' ]?is",
            r"r[ée]gime\s+fiscal\s+d[' ]?exon[ée]ration",
            r"soumises\s+[àa]\s+la\s+tva",
            r"exon[èe]re\s+de\s+tout\s+imp[ôo]t",
            r"exon[ée]ration\s+fiscale",
            r"d[' ]?exon[ée]ration",
        ],
        "tax_incentive": [
            r"avantages?\s+fiscaux",
            r"incitations?\s+fiscales",
            r"dons\s+accord[ée]s\s+aux\s+œuvres",
            r"d[ée]ductibilit[ée]\s+fiscale",
            r"r[ée]gime\s+fiscal\s+d[' ]?exon[ée]ration",
            r"droit\s+fiscal\s+fran[çc]ais",
        ],
        "penalties": [
            r"p[ée]nalit[ée]s\s+de\s+retard",
            r"contr[ôo]le\s+fiscal",
            r"obligations\s+d[ée]claratives\s+mensuelles",
            r"tenue\s+de\s+la\s+comptabilit[ée]\s+fiscale",
            r"omission\s+d[ée]clarative",
            r"obligation\s+de\s+d[ée]claration\s+fiscale",
            r"[ée]vasion\s+fiscale",
        ]
    },
    "investissement": {
        "investment_law": [
            r"loi\s+2016[- ]?71",
            r"d[ée]cret\s+2017[- ]?389",
            r"d[ée]claration\s+d[' ]?investissement",
            r"projets?\s+d[' ]?int[ée]r[êe]t\s+national",
            r"accord\s+de\s+principe\s+de\s+la\s+tia",
            r"loi\s+sur\s+l[' ]?investissement",
            r"code\s+des\s+investissements",
            r"d[ée]ch[ée]ance\s+et\s+de\s+remboursement\s+des\s+primes",
            r"commission\s+de\s+la\s+tia",
            r"garanties\s+de\s+rapatriement",
            r"forme.*primes\s+d[' ]?investissement",
            r"question\s+sur\s+l[' ]?investissement",
            r"agr[ée]ment\s+tia",
            r"\btia\b",
        ],
        "investment_prime": [
            r"primes?\s+de\s+d[ée]veloppement\s+r[ée]gional",
            r"primes?\s+financi[èe]res?",
            r"primes?\s+d[' ]?investissement",
            r"prime\s+de\s+mont[ée]e",
            r"prime\s+de\s+d[ée]veloppement\s+durable",
            r"plafond\s+des\s+primes",
            r"tranches\s+de\s+primes",
            r"cumuler\s+deux\s+primes",
            r"taux\s+de\s+prime",
            r"primes?\s+de\s+l[' ]?apii",
            r"incitations\s+d[' ]?investissement",
            r"primes\s+accord[ée]es",
            r"primes\s+de\s+p[êe]che",
            r"aides\s+financi[èe]res",
        ],
        "regional_development": [
            r"d[ée]veloppement\s+r[ée]gional",
            r"zdr\b",
            r"travaux\s+d[' ]?infrastructure\s+dans\s+les\s+zones",
            r"premier\s+et\s+deuxi[èe]me\s+groupe",
            r"groupe\s+[12]",
            r"infrastructures\s+de\s+transport.*climat",
            r"donn[ée]es\s+d[' ]?ensoleillement",
            r"climat\s+et\s+des\s+primes",
            r"oasis\s+dans\s+le\s+d[ée]sert",
            r"caract[ée]ristiques\s+g[ée]ographiques",
        ],
        "subsidy": [
            r"prise\s+en\s+charge\s+des\s+travaux",
            r"prise\s+en\s+charge\s+patronale",
            r"nouveaux\s+promoteurs\s+d[' ]?investissement",
            r"nouveaux\s+promoteurs",
        ],
        "agriculture": [
            r"agricole",
            r"premi[èe]re\s+transformation",
            r"huile\s+d[' ]?olive",
            r"dattes\b",
            r"aquaculture|p[êe]che",
            r"terres\s+agricoles",
            r"agro[- ]industriel",
            r"agro[- ]alimentaire",
        ],
        "industry": [
            r"projet\s+d[' ]?investissement\s+industriel",
            r"textile\b",
            r"investissement\s+industriel",
            r"soci[ée]t[ée]\s+industrielle",
            r"projet\s+industriel",
            r"usine\s+textile",
            r"agro[- ]industriel",
            r"entreprise\s+industrielle",
        ],
        "energy": [
            r"[ée]nergies?\s+renouvelables?",
            r"d[ée]veloppement\s+durable",
            r"photovolta[ïi]que",
            r"potentiel\s+[ée]olien",
        ],
        "photovoltaic": [
            r"photovolta[ïi]que",
            r"panneaux\s+photovolta[ïi]ques",
            r"centrale\s+photovolta[ïi]que",
        ],
        "startup": [
            r"startups?",
            r"projets\s+innovants",
        ],
        "pme": [
            r"pme\s+innovantes?",
        ],
        "apii": [
            r"\bapii\b",
        ],
        "foreign_investor": [
            r"investisseur\s+direct\s+[ée]tranger",
            r"[ée]tranger\s+peut\s+acheter",
            r"investisseur\s+[ée]tranger",
        ],
        "tourism": [
            r"construire\s+un\s+h[ôo]tel",
            r"donn[ée]es\s+touristiques",
            r"h[ôo]tel\s+[àa]\s+djerba",
            r"h[ôo]tel",
        ]
    },
    "echange": {
        "foreign_currency_account": [
            r"compte\s+professionnel\s+en\s+devises",
            r"compte\s+sp[ée]cial\s+en\s+devises",
            r"compte\s+bancaire\s+en\s+devises",
            r"comptes?\s+en\s+devises",
            r"comptes?\s+bancaires?\s+en\s+devises",
            r"autorisations?\s+de\s+compte\s+en\s+devises",
            r"compte\s+en\s+devises",
            r"formalit[ée]s\s+de\s+compte\s+en\s+devises",
        ],
        "authorized_intermediary": [
            r"interm[ée]diaire\s+agr[ée][ée]",
        ],
        "tourist_allowance": [
            r"allocation\s+touristique",
            r"allocation\s+pour\s+voyages?\s+d[' ]?affaires",
            r"\bava\b",
        ],
        "export": [
            r"rapatriement\s+des\s+recettes\s+d[' ]?exportation",
            r"sanctions.*non[- ]rapatriement",
            r"cr[ée]ance\s+d[' ]?exportation",
            r"non[- ]rapatriement\s+des\s+recettes",
        ],
        "exporter": [
            r"exportateurs?\s+de\s+services",
            r"soci[ée]t[ée]s?\s+(?:totalement\s+)?exportatrices?",
            r"cession\s+de\s+devises.*exportateurs",
            r"sa\s+exportatrice",
            r"exportateurs\s+et\s+dis\s+que\s+le\s+rapatriement",
            r"exportateurs\b",
            r"sarl\s+exportatrice",
        ],
        "convertible_account": [
            r"comptes?\s+convertibles?\s+en\s+dinars",
            r"compte\s+en\s+dinars\s+convertibles",
        ],
        "non_resident": [
            r"non[- ]r[ée]sident",
            r"non[- ]r[ée]sidents",
            r"r[ée]sidence\s+au\s+sens",
            r"expert\s+[ée]tranger\s+non[- ]r[ée]sident",
            r"associ[ée]\s+non[- ]r[ée]sident",
        ],
        "resident": [
            r"r[ée]sidents?\s+tunisiens?",
            r"notion\s+de\s+r[ée]sidence",
            r"r[ée]sident\s+tunisien",
            r"tous\s+les\s+r[ée]sidents",
        ],
        "bct": [
            r"\bbct\b",
            r"banque\s+centrale",
        ],
        "transfer": [
            r"rapatriement",
            r"transfert\s+bancaire\s+de\s+capitaux",
            r"rapatrier\s+leurs\s+devises",
            r"transferts?\s+de\s+devises",
            r"transfert\s+de\s+salaire",
            r"transferts?\s+de\s+devises\s+et\s+dividendes",
            r"r[ée]gularisation.*aupr[èe]s\s+de\s+la\s+bct",
            r"cession\s+de\s+devises",
            r"cessions?\s+de\s+parts\s+sociales\s+[àa]\s+un\s+associ[ée]\s+non[- ]r[ée]sident",
            r"transf[ée]rer\s+un\s+million\s+d[' ]?euros",
            r"rapatriement\s+(?:de\s+|des\s+)?b[ée]n[ée]fices",
            r"rapatrier\s+mes\s+b[ée]n[ée]fices",
            r"transfert\s+illimit[ée]\s+de\s+devises",
        ],
        "bank_domiciliation": [
            r"domiciliation\s+bancaire",
        ],
        "import": [
            r"importation\s+de\s+biens",
            r"importation\s+de\s+devises",
            r"op[ée]ration\s+d[' ]?importation",
            r"importer\s+des\s+voitures",
        ],
        "tre": [
            r"\btre\b",
            r"tunisiens?\s+r[ée]sidant\s+[àa]\s+l[' ]?[ée]tranger",
        ],
        "penalties": [
            r"sanctions\s+pr[ée]vues\s+par\s+le\s+code\s+des\s+changes",
            r"strictement\s+prohib[ée]\s+par\s+le\s+code\s+des\s+changes",
        ],
        "bank": [
            r"contrats\s+bancaires\s+de\s+couverture",
        ],
        "study_abroad": [
            r"[ée]tudes\s+universitaires\s+[àa]\s+l[' ]?[ée]tranger",
        ],
        "documentary_credit": [
            r"cr[ée]dits?\s+documentaires?",
        ],
        "exchange_code": [
            r"code\s+des\s+changes",
            r"op[ée]ration\s+de\s+change\s+courante",
            r"r[ée]glementation\s+des\s+changes",
            r"autorisations?\s+de\s+change",
            r"restrictions\s+de\s+change",
            r"garanties\s+de\s+rapatriement",
        ]
    },
    "entreprise": {
        "sarl": [
            r"\bsarl\b",
            r"g[ée]rant\s+dans\s+une\s+sarl",
            r"cession\s+de\s+parts\s+sociales.*sarl",
            r"transformation\s+d[' ]?une\s+suarl\s+unipersonnelle\s+en\s+sarl",
            r"sarl\s+ou\s+sa\b",
            r"soci[ée]t[ée]s\s+totalement\s+exportatrices",
        ],
        "suarl": [
            r"\bsuarl\b",
            r"associ[ée]\s+unique\s+dans\s+plusieurs\s+suarl",
        ],
        "sa": [
            r"soci[ée]t[ée]\s+anonyme",
            r"\bsa\b",
            r"conseil\s+d[' ]?administration.*sa",
            r"actions\s+dans\s+une\s+soci[ée]t[ée]\s+anonyme",
            r"abus\s+de\s+majorit[ée]\s+dans\s+une\s+sa",
            r"sa\s+exportatrice",
        ],
        "constitution": [
            r"constitution\s+d[' ]?une\s+sarl",
            r"immatriculation\s+d[' ]?une\s+soci[ée]t[ée]",
            r"cr[ée]er\s+une\s+soci[ée]t[ée]",
            r"statuts\s+d[' ]?une\s+suarl",
            r"publication\s+au\s+jort",
            r"constitution\s+ou\s+restructuration",
            r"mentions\s+dans\s+les\s+statuts",
            r"formalit[ée]s\s+statutaires",
            r"statuts\s+[àa]\s+d[ée]poser",
            r"formalit[ée]s\s+de\s+cr[ée]ation\s+d[' ]?entreprise",
            r"cr[ée]er\s+une\s+entreprise",
            r"cr[ée]er\s+une\s+sa",
            r"soci[ée]t[ée]\s+cr[ée]e",
            r"statuts\s+de\s+sa",
        ],
        "company_registration": [
            r"registre\s+national\s+des\s+entreprises",
            r"\brne\b",
            r"d[ée]poser\s+les\s+[ée]tats\s+financiers\s+annuels\s+approuv[ée]s",
            r"immatriculation\s+au\s+rne",
        ],
        "share_capital": [
            r"capital\s+social",
            r"cession\s+de\s+parts\s+sociales",
            r"augmentation\s+de\s+capital\s+social",
            r"transmission\s+des\s+actions",
            r"titres\s+n[ée]gociables\s+en\s+bourse",
            r"capitaux\s+propres",
            r"cessions?\s+de\s+parts\s+sociales",
        ],
        "management": [
            r"g[ée]rant\s+dans\s+une\s+sarl",
            r"responsabilit[ée]\s+juridique\s+personnelle\s+des\s+g[ée]rants",
            r"conseil\s+d[' ]?administration",
            r"abus\s+de\s+majorit[ée]",
            r"interdit\s+[àa]\s+un\s+g[ée]rant",
        ],
        "auditor": [
            r"commissaire\s+aux\s+comptes",
        ],
        "general_meeting": [
            r"assembl[ée]e\s+g[ée]n[ée]rale\s+extraordinaire",
            r"assembl[ée]e\s+g[ée]n[ée]rale\s+ordinaire",
            r"d[ée]cision\s+l[' ]?ag\s+doit[- ]elle\s+prendre",
        ],
        "liquidation": [
            r"dissolution\s+anticip[ée]e\s+et\s+de\s+liquidation",
            r"faillite\s+de\s+la\s+soci[ée]t[ée]",
            r"nomination\s+d[' ]?un\s+liquidateur",
        ],
        "company_code": [
            r"code\s+des\s+soci[ée]t[ée]s\s+commerciales",
            r"soci[ée]t[ée]\s+par\s+actions\s+simplifi[ée]e",
            r"code\s+des\s+soci[ée]t[ée]s",
        ]
    }
}


def extract_domain_tags(question: str, domains: List[str]) -> Dict[str, List[str]]:
    """Extrait les tags applicables pour chaque domaine spécifié."""
    res: Dict[str, List[str]] = {}
    for d in domains:
        if d not in DOMAIN_TAG_PATTERNS:
            continue
        d_tags: List[str] = []
        for tag, patterns in DOMAIN_TAG_PATTERNS[d].items():
            for p in patterns:
                if re.search(p, question, re.IGNORECASE):
                    d_tags.append(tag)
                    break
        if d_tags:
            res[d] = sorted(list(set(d_tags)))
    return res
