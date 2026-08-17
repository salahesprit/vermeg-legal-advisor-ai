"""Renderer comparatif — tableau Markdown à partir des faits du KnowledgeGraph.

Branche isolée : n'altère ni retrieval, ni fusion, ni clarification.
Aucun contenu inventé : cellules vides si aucune disposition dans les faits.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Dict, List, Optional, Sequence, Tuple

from investment_engine.agents.base import DomainKnowledge, KnowledgeGraph, LegalFactEntry
from investment_engine.domain_detection import DOMAIN_ORDER, LegalDomain

_EMPTY = "— Aucune disposition retrouvée —"
_NOT_IN_TEXTS = "— Non prévu dans les textes consultés —"

_DOMAIN_COLUMN: Dict[LegalDomain, str] = {
    "finance": "Loi de finances",
    "investment": "Loi sur l'investissement",
    "exchange": "Code des changes",
    "company": "Code des sociétés commerciales",
}

# Thèmes comparatifs (libellé affiché, motifs de matching sur les faits)
_THEME_SPECS: Tuple[Tuple[str, re.Pattern], ...] = (
    (
        "Importation d'équipements",
        re.compile(
            r"import|equipement|franchise|douan|materiel|camion|position\s+tarifaire",
            re.I,
        ),
    ),
    (
        "Comptes en devises",
        re.compile(
            r"compte.{0,30}devis|devises?|change|transfert|rapatriement|domiciliation",
            re.I,
        ),
    ),
    (
        "Avantages fiscaux",
        re.compile(
            r"fiscal|exoneration|abattement|impot|tva|avantage|privilege\s+fiscal|"
            r"suspension|all[eè]gement",
            re.I,
        ),
    ),
    (
        "Avantages douaniers",
        re.compile(r"douan|franchise|droit\s+de\s+douane|ddl|ddc", re.I),
    ),
    (
        "Investissement / primes",
        re.compile(r"prime|investissement|zdr|incitation|projet", re.I),
    ),
)

_STRUCTURAL_ROWS: Tuple[str, ...] = (
    "Conditions",
    "Bénéficiaires",
    "Exceptions",
    "Obligations",
    "Articles / fondements",
)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


def _escape_cell(text: str) -> str:
    s = re.sub(r"\s+", " ", (text or "").strip())
    s = s.replace("|", "/").replace("\n", " ")
    return s


def _fact_blob(entry: LegalFactEntry) -> str:
    parts = [
        entry.label or "",
        entry.description or "",
        entry.text or "",
        " ".join(entry.conditions or []),
        " ".join(entry.beneficiaries or []),
        " ".join(entry.exceptions or []),
        " ".join(entry.sources or []),
    ]
    return " ".join(parts)


def _format_fact_cell(entry: LegalFactEntry) -> str:
    """Une cellule à partir d'un seul fait — sans inventer de champs absents."""
    chunks: List[str] = []
    label = (entry.label or "").strip()
    desc = (entry.description or "").strip()
    text = (entry.text or "").strip()

    if label:
        chunks.append(label.rstrip("."))
    if desc and desc.casefold() != label.casefold():
        chunks.append(desc.rstrip("."))
    elif text and text.casefold() != label.casefold() and (
        not desc or text.casefold() != desc.casefold()
    ):
        # Évite de redoubler « label : desc » déjà dans text
        if label and text.casefold().startswith(label.casefold()):
            rest = text[len(label) :].lstrip(" :—-")
            if rest and (not desc or rest.casefold() != desc.casefold()):
                chunks.append(rest.rstrip("."))
        elif not label:
            chunks.append(text.rstrip("."))

    if entry.beneficiaries:
        chunks.append("Bénéficiaires : " + " ; ".join(entry.beneficiaries[:3]))
    if entry.conditions:
        chunks.append("Conditions : " + " ; ".join(entry.conditions[:4]))
    if entry.exceptions:
        chunks.append("Exceptions : " + " ; ".join(entry.exceptions[:3]))
    if entry.sources:
        sources = list(dict.fromkeys(entry.sources))[:3]
        chunks.append("Sources : " + " ; ".join(sources))

    if not chunks:
        return ""
    # Limite lisibilité cellule
    joined = " — ".join(chunks)
    if len(joined) > 420:
        joined = joined[:417].rstrip() + "…"
    return joined


def _collect_view_facts(view: DomainKnowledge) -> List[LegalFactEntry]:
    out: List[LegalFactEntry] = []
    for attr in (
        "advantages",
        "obligations",
        "conditions",
        "restrictions",
        "beneficiaries",
        "loss_of_benefits",
        "sanctions",
    ):
        out.extend(list(getattr(view, attr, None) or []))
    return out


def _extract_fiscal_years(src: str) -> List[int]:
    years: List[int] = []
    for m in re.finditer(r"Ann[ée]e\s+(20\d{2})", src or "", re.I):
        yi = int(m.group(1))
        if yi not in years:
            years.append(yi)
    for m in re.finditer(r"loi de finances pour l['’]ann[ée]e\s+(20\d{2})", src or "", re.I):
        yi = int(m.group(1))
        if yi not in years:
            years.append(yi)
    for m in re.finditer(r"lois_finances_tn_(20\d{2})", src or "", re.I):
        yi = int(m.group(1))
        if yi not in years:
            years.append(yi)
    for m in re.finditer(r"Loi de finances\s+(20\d{2})", src or "", re.I):
        yi = int(m.group(1))
        if yi not in years:
            years.append(yi)
    if not years:
        for m in re.finditer(r"\b(202[3-9]|203\d)\b", src or ""):
            yi = int(m.group(1))
            if yi not in years:
                years.append(yi)
    return years


def _fact_matches_year(entry: LegalFactEntry, year: int) -> bool:
    for s in entry.sources or []:
        if year in _extract_fiscal_years(s):
            return True
    blob = f"{entry.label or ''} {entry.text or ''} {entry.description or ''}"
    return str(year) in blob


def _years_from_sources(sources: Sequence[str]) -> List[int]:
    years: List[int] = []
    for src in sources or []:
        for yi in _extract_fiscal_years(src):
            if yi not in years:
                years.append(yi)
    return years


def _column_label(view: DomainKnowledge) -> str:
    raw = (view.title or "").strip()
    if re.match(r"^[IVX]+\.\s+", raw):
        raw = raw.split(".", 1)[-1].strip()
    base = raw or _DOMAIN_COLUMN.get(view.domain, view.domain)

    if view.domain == "finance" and not re.search(r"20\d{2}", base):
        years: List[int] = []
        for entry in _collect_view_facts(view):
            years.extend(_years_from_sources(entry.sources))
        years = sorted(set(years))
        if len(years) == 1:
            return f"Loi de finances {years[0]}"
        if len(years) > 1:
            return f"Loi de finances ({', '.join(str(y) for y in years)})"
    return base


def _extract_themes_from_question(question: str) -> List[str]:
    """Thèmes de lignes : d'abord les sujets nommés dans la question, sinon motifs présents."""
    q = question or ""
    themes: List[str] = []

    m = re.search(
        r"concernant\s+(.+?)\s+entre\b",
        q,
        re.I | re.S,
    )
    if m:
        raw = m.group(1)
        parts = re.split(r"\s*,\s*|\s+et\s+", raw)
        for part in parts:
            label = re.sub(r"\s+", " ", part.strip(" .;:"))
            label = re.sub(
                r"^(?:l['’]|les?\s+|la\s+|le\s+|des?\s+|du\s+)",
                "",
                label,
                flags=re.I,
            ).strip()
            if len(label) >= 4:
                themes.append(label[:1].upper() + label[1:])

    if not themes:
        qn = _normalize(q)
        for label, pat in _THEME_SPECS:
            if pat.search(qn):
                themes.append(label)

    # Déduplique en conservant l'ordre
    seen: set = set()
    out: List[str] = []
    for t in themes:
        key = _normalize(t)
        if key and key not in seen:
            seen.add(key)
            out.append(t)
    return out


def _theme_pattern(theme: str) -> re.Pattern:
    for label, pat in _THEME_SPECS:
        if _normalize(label) == _normalize(theme):
            return pat
    # Motifs dérivés du libellé libre (ex. « importation d'équipements »)
    tokens = [
        t
        for t in re.findall(r"[a-zà-ÿ]{4,}", _normalize(theme))
        if t
        not in {
            "dans",
            "pour",
            "avec",
            "entre",
            "selon",
            "concernant",
            "applicable",
            "applicables",
            "dispositions",
        }
    ]
    if not tokens:
        return re.compile(r"$a")  # never matches
    return re.compile("|".join(re.escape(t) for t in tokens[:6]), re.I)


def _facts_for_theme(
    view: DomainKnowledge,
    theme: str,
    *,
    extra_entries: Optional[Sequence[LegalFactEntry]] = None,
) -> List[LegalFactEntry]:
    pat = _theme_pattern(theme)
    matched: List[LegalFactEntry] = []
    pool = list(view.advantages or []) + list(extra_entries or [])
    seen: set = set()
    for entry in pool:
        key = ((entry.label or entry.text or "")[:120], tuple(entry.sources or []))
        if key in seen:
            continue
        if pat.search(_fact_blob(entry)):
            seen.add(key)
            matched.append(entry)
    if not matched and view.domain == "finance" and re.search(
        r"fiscal|avantage", _normalize(theme)
    ):
        matched = list(view.advantages or [])
    return matched


def _merged_for_domain(
    kg: KnowledgeGraph,
    domain: LegalDomain,
) -> List[LegalFactEntry]:
    out: List[LegalFactEntry] = []
    for entry in kg.merged_advantages or []:
        if domain in (entry.domains or []):
            out.append(entry)
    return out


def _cell_for_structural_row(view: DomainKnowledge, row: str) -> str:
    rn = _normalize(row)
    bits: List[str] = []

    if rn.startswith("condition"):
        for entry in list(view.conditions or []):
            cell = _format_fact_cell(entry)
            if cell:
                bits.append(cell)
        for entry in view.advantages or []:
            for c in entry.conditions or []:
                if c and c not in bits:
                    bits.append(c)
    elif rn.startswith("beneficia"):
        for entry in list(view.beneficiaries or []):
            cell = _format_fact_cell(entry)
            if cell:
                bits.append(cell)
        for entry in view.advantages or []:
            for b in entry.beneficiaries or []:
                if b and b not in bits:
                    bits.append(b)
    elif rn.startswith("exception"):
        for entry in view.advantages or []:
            for e in entry.exceptions or []:
                if e and e not in bits:
                    bits.append(e)
        for entry in view.restrictions or []:
            cell = _format_fact_cell(entry)
            if cell:
                bits.append(cell)
    elif rn.startswith("obligation"):
        for entry in list(view.obligations or []):
            cell = _format_fact_cell(entry)
            if cell:
                bits.append(cell)
    elif "article" in rn or "fondement" in rn:
        sources: List[str] = []
        for entry in _collect_view_facts(view):
            for s in entry.sources or []:
                if s and s not in sources:
                    sources.append(s)
        bits.extend(sources[:6])

    if not bits:
        if not view.has_content:
            return _NOT_IN_TEXTS
        return _EMPTY
    joined = " ; ".join(bits)
    if len(joined) > 420:
        joined = joined[:417].rstrip() + "…"
    return joined


def _cell_for_theme(
    view: DomainKnowledge,
    theme: str,
    *,
    extra_entries: Optional[Sequence[LegalFactEntry]] = None,
) -> str:
    facts = _facts_for_theme(view, theme, extra_entries=extra_entries)
    if not facts:
        if not view.queried:
            return _NOT_IN_TEXTS
        if not view.has_content and not extra_entries:
            return _NOT_IN_TEXTS
        return _EMPTY
    cells = [_format_fact_cell(f) for f in facts[:3]]
    cells = [c for c in cells if c]
    if not cells:
        return _EMPTY
    joined = " || ".join(cells)
    if len(joined) > 480:
        joined = joined[:477].rstrip() + "…"
    return joined


def _select_columns(kg: KnowledgeGraph) -> List[DomainKnowledge]:
    """Colonnes = vues domaine interrogées, ordre canonique ; sinon toutes les vues."""
    by_domain = {v.domain: v for v in (kg.domain_views or [])}
    ordered: List[DomainKnowledge] = []
    preferred = list(kg.domains) if kg.domains else list(DOMAIN_ORDER)
    for d in preferred:
        if d in by_domain and by_domain[d] not in ordered:
            ordered.append(by_domain[d])
    for v in kg.domain_views or []:
        if v not in ordered:
            ordered.append(v)

    # Si une seule vue (ex: finance) mais que plusieurs années sont interrogées ou présentes
    if len(ordered) == 1 and ordered[0].domain == "finance":
        view = ordered[0]
        detected_years = set()
        for f in _collect_view_facts(view):
            for s in f.sources or []:
                detected_years.update(_extract_fiscal_years(s))
            for y in re.findall(r"\b(202[3-9]|203\d)\b", f.text or ""):
                detected_years.add(int(y))
        for y in re.findall(r"\b(202[3-9]|203\d)\b", kg.question or ""):
            detected_years.add(int(y))
        for s in kg.sources or []:
            detected_years.update(_extract_fiscal_years(s))

        # Filtrer uniquement les années d'intérêt
        sorted_years = sorted(detected_years)
        if len(sorted_years) >= 2:
            sub_views: List[DomainKnowledge] = []
            for y in sorted_years:
                year_advs = [f for f in view.advantages if _fact_matches_year(f, y)]
                # Si aucun avantage spécifique pour cette année mais des articles sont disponibles :
                if not year_advs and kg.articles:
                    from investment_engine.compact_report import compact_source_citation
                    for a in kg.articles:
                        art_y = a.get("fiscal_year")
                        if not art_y:
                            for cy in _extract_fiscal_years(compact_source_citation(a)):
                                art_y = cy
                                break
                        if art_y == y:
                            theme = (a.get("theme") or a.get("chunk_text") or "").strip()
                            if theme:
                                src = compact_source_citation(a)
                                entry = LegalFactEntry(
                                    label=theme[:120],
                                    text=theme,
                                    sources=[src] if src else [],
                                    domains=["finance"],
                                )
                                year_advs.append(entry)

                sub = DomainKnowledge(
                    domain="finance",
                    title=f"Loi de finances {y}",
                    advantages=year_advs,
                    obligations=[f for f in view.obligations if _fact_matches_year(f, y)],
                    conditions=[f for f in view.conditions if _fact_matches_year(f, y)],
                    restrictions=[f for f in view.restrictions if _fact_matches_year(f, y)],
                    loss_of_benefits=[f for f in view.loss_of_benefits if _fact_matches_year(f, y)],
                    sanctions=[f for f in view.sanctions if _fact_matches_year(f, y)],
                    beneficiaries=[f for f in view.beneficiaries if _fact_matches_year(f, y)],
                    queried=True,
                )
                sub_views.append(sub)
            return sub_views

    return ordered


def _markdown_table(
    columns: Sequence[str],
    rows: Sequence[Tuple[str, Sequence[str]]],
) -> List[str]:
    header = "| Domaine | " + " | ".join(_escape_cell(c) for c in columns) + " |"
    sep = "|---------| " + " | ".join("---" for _ in columns) + " |"
    lines = [header, sep]
    for theme, cells in rows:
        line = (
            "| "
            + _escape_cell(theme)
            + " | "
            + " | ".join(_escape_cell(c) for c in cells)
            + " |"
        )
        lines.append(line)
    return lines


def render_comparison_table(kg: KnowledgeGraph) -> str:
    """Construit la réponse comparative Markdown à partir des faits fusionnés."""
    columns_views = _select_columns(kg)
    if not columns_views:
        return (
            "### Réponse\n\n"
            "Les textes consultés ne permettent pas d'établir un tableau comparatif."
        )

    col_labels = [_column_label(v) for v in columns_views]
    themes = _extract_themes_from_question(kg.question)
    if not themes:
        # Fallback : lignes d'avantages génériques + structure
        themes = ["Dispositions applicables"]

    rows: List[Tuple[str, List[str]]] = []
    for theme in themes:
        cells = [
            _cell_for_theme(
                v,
                theme,
                extra_entries=_merged_for_domain(kg, v.domain),
            )
            for v in columns_views
        ]
        rows.append((theme, cells))

    for structural in _STRUCTURAL_ROWS:
        # Évite doublon si déjà un thème « conditions » etc.
        if any(_normalize(structural) in _normalize(t) or _normalize(t) in _normalize(structural) for t in themes):
            continue
        cells = [_cell_for_structural_row(v, structural) for v in columns_views]
        # N'ajoute la ligne que si au moins une cellule a du contenu réel
        if any(c not in (_EMPTY, _NOT_IN_TEXTS) for c in cells) or any(
            not v.has_content for v in columns_views
        ):
            rows.append((structural, cells))

    parts: List[str] = [
        "### Réponse",
        "",
        "**Tableau comparatif**",
        "",
    ]
    parts.extend(_markdown_table(col_labels, rows))
    parts.append("")
    parts.append(
        "_Tableau établi uniquement à partir des faits extraits des textes consultés "
        "(aucune disposition inventée)._"
    )
    parts.append("")

    # Articles / sources globales (faits uniquement)
    all_sources: List[str] = []
    for src in kg.sources or []:
        if src and src not in all_sources:
            all_sources.append(src)
    for view in columns_views:
        for entry in _collect_view_facts(view):
            for s in entry.sources or []:
                if s and s not in all_sources:
                    all_sources.append(s)
    if all_sources:
        parts.extend(["**Articles et sources consultés**", ""])
        parts.extend(f"• {s}" for s in all_sources[:12])
        parts.append("")

    if kg.cross_links:
        parts.extend(["**Interactions entre régimes**", ""])
        for link in kg.cross_links[:5]:
            text = getattr(link, "text", None) or getattr(link, "description", None) or str(link)
            if text:
                parts.append(f"• {text}")
        parts.append("")

    return "\n".join(parts).strip()


def _is_multi_corpus_comparison(question: str) -> bool:
    """Compare … entre Code des changes / loi investissement / LF (sans 2 années)."""
    q = question or ""
    if not re.search(
        r"\bcompar(?:er|aison|e)\b|\bdiff[ée]rence\b|\bentre\b.{0,120}\bet\b",
        q,
        re.I | re.S,
    ):
        return False
    corpora = 0
    if re.search(r"code\s+des\s+changes", q, re.I):
        corpora += 1
    if re.search(r"loi\s+sur\s+l['’]?\s*investissement|loi\s+(?:de\s+l['’]?)?investissement", q, re.I):
        corpora += 1
    if re.search(r"loi\s+de\s+finances?|\blf\s*20\d{2}\b", q, re.I):
        corpora += 1
    return corpora >= 2


def should_render_comparison(question: str) -> bool:
    """True si la question active un rendu tableau comparatif."""
    from investment_engine.comparison_request import detect_comparison_request

    req = detect_comparison_request(question or "")
    if req is not None and bool(req.comparison_mode):
        return True
    return _is_multi_corpus_comparison(question or "")


__all__ = [
    "render_comparison_table",
    "should_render_comparison",
]
