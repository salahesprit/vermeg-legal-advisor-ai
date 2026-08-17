"""Synthèse comparative lois de finances (ex. TVA 2024 vs 2026)."""

from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from investment_engine.compact_report import LegalFacts

_YEAR_RE = re.compile(r"\b(20\d{2})\b")

_TOPIC_LABELS: Dict[str, str] = {
    "tva": "TVA",
    "impot_revenu": "Impôt sur le revenu",
    "impot_societes": "Impôt sur les sociétés",
    "douane_importation": "Douane / importation",
    "exoneration_avantage_fiscal": "Exonérations et avantages fiscaux",
    "pme_startups": "PME / startups",
    "environnement_energie": "Énergie / environnement",
}

_TOPIC_FILTERS: Dict[str, re.Pattern] = {
    "tva": re.compile(
        r"TVA|taxe\s+sur\s+la\s+valeur\s+ajout[ée]e|cr[ée]dit.{0,25}TVA|"
        r"taux.{0,30}TVA|remboursement.{0,30}TVA",
        re.I,
    ),
    "impot_revenu": re.compile(r"imp[ôo]t\s+sur\s+le\s+revenu|IRPP|bar[èe]me", re.I),
    "impot_societes": re.compile(r"imp[ôo]t\s+sur\s+les\s+soci[ée]t[ée]s|\bIS\b", re.I),
    "douane_importation": re.compile(r"douane|importation|droits\s+de\s+douane", re.I),
}


def is_finance_comparison_question(
    question: str,
    intent: Optional[Dict[str, Any]] = None,
) -> bool:
    """Question comparative entre au moins deux exercices / lois de finances."""
    from knowledge.cumulative_benefits import is_cumulative_benefits_question

    if is_cumulative_benefits_question(question):
        return False
    if intent is None:
        from Query_assistant import detect_intent
        intent = detect_intent(question)
    years = intent.get("years") or sorted({int(y) for y in _YEAR_RE.findall(question or "")})
    return bool(intent.get("is_comparison") and len(years) >= 2)


def _comparison_topic(
    question: str,
    intent: Optional[Dict[str, Any]],
) -> Tuple[str, Optional[str], Optional[re.Pattern]]:
    """Retourne (libellé affiché, tag interne, filtre regex)."""
    tags = list((intent or {}).get("tags") or [])
    if tags:
        tag = tags[0]
        return _TOPIC_LABELS.get(tag, tag.replace("_", " ").title()), tag, _TOPIC_FILTERS.get(tag)

    q = question or ""
    if re.search(r"\btva\b|taxe\s+sur\s+la\s+valeur\s+ajout", q, re.I):
        return "TVA", "tva", _TOPIC_FILTERS["tva"]
    if re.search(r"\bIRPP\b|imp[ôo]t\s+sur\s+le\s+revenu", q, re.I):
        return "Impôt sur le revenu", "impot_revenu", _TOPIC_FILTERS["impot_revenu"]
    if re.search(r"imp[ôo]t\s+sur\s+les\s+soci", q, re.I):
        return "Impôt sur les sociétés", "impot_societes", _TOPIC_FILTERS["impot_societes"]
    return "Dispositions fiscales", None, None


def _article_text(article: Dict[str, Any]) -> str:
    theme = (article.get("theme") or "").strip()
    body = (article.get("full_article_text") or article.get("chunk_text") or "").strip()
    if theme and body:
        return f"{theme}. {body}"
    return theme or body


def _is_relevant(article: Dict[str, Any], topic_filter: Optional[re.Pattern]) -> bool:
    if not topic_filter:
        return True
    return bool(topic_filter.search(_article_text(article)))


def _clean_sentence(sentence: str) -> str:
    s = re.sub(r"\s+", " ", (sentence or "").strip())
    s = re.sub(r"^[;\s\-–—]+", "", s)
    if s and s[-1] not in ".!?":
        s += "."
    return s


def _extract_sentences(text: str, *, topic_filter: Optional[re.Pattern] = None) -> List[str]:
    if not text:
        return []
    chunks = re.split(r"(?<=[.;!?])\s+|\n+", text)
    out: List[str] = []
    seen: set = set()
    for raw in chunks:
        s = _clean_sentence(raw)
        if len(s) < 25 or len(s) > 280:
            continue
        if topic_filter and not topic_filter.search(s):
            continue
        key = s.casefold()
        if key not in seen:
            seen.add(key)
            out.append(s)
    return out


def _score_sentence(sentence: str, topic_filter: Optional[re.Pattern] = None) -> int:
    score = min(len(sentence), 180)
    if topic_filter and topic_filter.search(sentence):
        score += 60
    if re.search(r"\btaux\b|\bassujetti\b|cr[ée]dit|remboursement|suspension", sentence, re.I):
        score += 25
    if re.match(r"^[a-zà-ÿ]", sentence):
        score -= 35
    if re.search(r"^(par |au |en matière|comme en|des |du |de la )", sentence, re.I):
        score -= 25
    if sentence.count("(") != sentence.count(")"):
        score -= 20
    return score


def _summarize_article(
    article: Dict[str, Any],
    *,
    topic_filter: Optional[re.Pattern] = None,
) -> Optional[str]:
    text = _article_text(article)
    sentences = _extract_sentences(text, topic_filter=topic_filter)
    if not sentences:
        if topic_filter and not topic_filter.search(text):
            return None
        theme = (article.get("theme") or "").strip()
        if theme and len(theme) >= 20 and (not topic_filter or topic_filter.search(theme)):
            return _clean_sentence(theme)
        return None
    best = max(sentences, key=lambda s: _score_sentence(s, topic_filter))
    return best


def _group_by_year(
    articles: List[Dict[str, Any]],
    years: List[int],
) -> Dict[int, List[Dict[str, Any]]]:
    by_year: Dict[int, List[Dict[str, Any]]] = {y: [] for y in years}
    for article in articles:
        year = article.get("fiscal_year")
        if year in by_year:
            by_year[year].append(article)
    return by_year


def _year_bullets(
    year_articles: List[Dict[str, Any]],
    *,
    topic_filter: Optional[re.Pattern],
    limit: int = 4,
) -> List[str]:
    bullets: List[str] = []
    seen: set = set()
    ranked = sorted(
        year_articles,
        key=lambda a: float(a.get("rerank_score") or 0),
        reverse=True,
    )
    for article in ranked:
        if topic_filter and not _is_relevant(article, topic_filter):
            continue
        summary = _summarize_article(article, topic_filter=topic_filter)
        if not summary:
            continue
        label = (article.get("article_label") or "Art.").strip()
        line = f"{label} — {summary}"
        key = summary.casefold()
        if key not in seen:
            seen.add(key)
            bullets.append(line)
        if len(bullets) >= limit:
            break
    return bullets


def _combined_year_text(
    year_articles: List[Dict[str, Any]],
    *,
    topic_filter: Optional[re.Pattern],
) -> str:
    parts: List[str] = []
    for article in year_articles:
        if topic_filter and not _is_relevant(article, topic_filter):
            continue
        parts.append(_article_text(article))
    return "\n".join(parts)


def _extract_tva_differences(text_a: str, text_b: str, *, year_a: int, year_b: int) -> List[str]:
    diffs: List[str] = []
    seen: set = set()

    def add(line: str) -> None:
        key = line.casefold()
        if key not in seen:
            seen.add(key)
            diffs.append(line)

    delays_a = set(re.findall(r"(\d+)\s+jours", text_a, re.I))
    delays_b = set(re.findall(r"(\d+)\s+jours", text_b, re.I))
    if delays_a and delays_b and delays_a != delays_b:
        add(
            f"Délai de remboursement / traitement du crédit de TVA : "
            f"{', '.join(sorted(delays_a))} jours ({year_a}) vs "
            f"{', '.join(sorted(delays_b))} jours ({year_b}), selon les extraits."
        )

    rates_a = set(re.findall(r"(\d+)\s*%", text_a))
    rates_b = set(re.findall(r"(\d+)\s*%", text_b))
    only_b = sorted(rates_b - rates_a, key=int)
    only_a = sorted(rates_a - rates_b, key=int)
    if only_b:
        add(
            f"Taux ou pourcentages mentionnés en {year_b} non présents dans les extraits {year_a} : "
            f"{', '.join(f'{r} %' for r in only_b)}."
        )
    if only_a and not only_b:
        add(
            f"Taux ou pourcentages présents en {year_a} absents des extraits {year_b} : "
            f"{', '.join(f'{r} %' for r in only_a)}."
        )

    if re.search(r"report|prorog|prolong", text_a, re.I) and not re.search(
        r"report|prorog|prolong", text_b, re.I,
    ):
        add(
            f"Des reports ou prorogations figurent dans les textes {year_a} "
            f"mais pas dans les extraits {year_b}."
        )
    if re.search(r"r[ée]vision|modif|all[èe]gement|assujetti", text_b, re.I) and not re.search(
        r"r[ée]vision|modif|all[èe]gement|assujetti", text_a, re.I,
    ):
        add(
            f"Les textes {year_b} mentionnent des révisions ou allègements "
            f"non repris dans les extraits {year_a}."
        )

    for pattern, label in (
        (r"cr[ée]dit.{0,20}TVA|remboursement.{0,20}TVA", "crédit / remboursement de TVA"),
        (r"suspension.{0,30}TVA", "suspension de TVA"),
        (r"assujetti.{0,30}TVA|r[ée]gime.{0,20}TVA", "régime / assujettissement TVA"),
    ):
        in_a = bool(re.search(pattern, text_a, re.I))
        in_b = bool(re.search(pattern, text_b, re.I))
        if in_a and not in_b:
            add(f"Dispositions sur le {label} présentes en {year_a} mais absentes des extraits {year_b}.")
        elif in_b and not in_a:
            add(
                f"Nouvelles dispositions sur le {label} introduites en {year_b} "
                f"(absentes des extraits {year_a})."
            )

    return diffs


def _extract_generic_differences(
    text_a: str,
    text_b: str,
    topic_label: str,
    *,
    year_a: int,
    year_b: int,
) -> List[str]:
    diffs = _extract_tva_differences(text_a, text_b, year_a=year_a, year_b=year_b)
    if diffs:
        return diffs
    if text_a.strip() and text_b.strip():
        return [
            f"Les extraits {topic_label} de chaque loi de finances portent sur des articles distincts ; "
            "voir le tableau comparatif et le détail par année ci-dessous."
        ]
    return [
        "Les textes consultés ne permettent pas d'identifier une évolution précise "
        "entre les deux années pour ce thème."
    ]


def _comparison_diff_fn(
    topic_tag: Optional[str],
    *,
    year_a: int,
    year_b: int,
    topic_label: str,
) -> Callable[[str, str], List[str]]:
    if topic_tag == "tva":
        return lambda a, b: _extract_tva_differences(a, b, year_a=year_a, year_b=year_b)
    return lambda a, b: _extract_generic_differences(
        a, b, topic_label, year_a=year_a, year_b=year_b,
    )


def _short_cell(text: str, *, max_len: int = 110) -> str:
    t = re.sub(r"\s+", " ", (text or "").strip())
    if not t:
        return "—"
    if len(t) <= max_len:
        return t
    cut = t[: max_len - 1].rsplit(" ", 1)[0]
    return cut.rstrip(".,;:") + "…"


def _theme_cell(text: str, pattern: str) -> str:
    if not (text or "").strip():
        return "—"
    if not re.search(pattern, text, re.I):
        return "—"
    for sentence in _extract_sentences(text):
        if re.search(pattern, sentence, re.I):
            return _short_cell(sentence)
    return "Prévu (voir détail ci-dessous)"


def _bullet_body(bullet: str) -> str:
    if " — " in bullet:
        return _short_cell(bullet.split(" — ", 1)[1])
    return _short_cell(bullet)


def _build_finance_comparison_table_rows(
    *,
    year_a: int,
    year_b: int,
    text_a: str,
    text_b: str,
    bullets_a: List[str],
    bullets_b: List[str],
    topic_tag: Optional[str],
) -> List[Tuple[str, str, str]]:
    rows: List[Tuple[str, str, str]] = []

    rates_a = sorted(set(re.findall(r"(\d+)\s*%", text_a)), key=int)
    rates_b = sorted(set(re.findall(r"(\d+)\s*%", text_b)), key=int)
    if rates_a or rates_b:
        rows.append((
            "Taux / pourcentages cités",
            ", ".join(f"{r} %" for r in rates_a) if rates_a else "—",
            ", ".join(f"{r} %" for r in rates_b) if rates_b else "—",
        ))

    theme_patterns = [
        ("Reports / prorogations", r"report|prorog|prolong"),
        ("Suspension de TVA", r"suspension.{0,40}TVA|suspension de la taxe"),
        ("Crédit / remboursement TVA", r"cr[ée]dit.{0,25}TVA|remboursement.{0,25}TVA"),
        ("Révision / allègement", r"r[ée]vision|all[èe]gement|assujetti"),
    ]
    if topic_tag != "tva":
        theme_patterns = [
            ("Reports / prorogations", r"report|prorog|prolong"),
            ("Allègement / exonération", r"all[èe]gement|exon[ée]ration|avantage"),
            ("Nouvelles mesures", r"institu|cr[ée][ée]|modif"),
        ]

    for aspect, pattern in theme_patterns:
        cell_a = _theme_cell(text_a, pattern)
        cell_b = _theme_cell(text_b, pattern)
        if cell_a != "—" or cell_b != "—":
            rows.append((aspect, cell_a, cell_b))

    if bullets_a or bullets_b:
        rows.append((
            "Extrait principal retenu",
            _bullet_body(bullets_a[0]) if bullets_a else "—",
            _bullet_body(bullets_b[0]) if bullets_b else "—",
        ))

    seen: set = set()
    unique_rows: List[Tuple[str, str, str]] = []
    for row in rows:
        key = row[0].casefold()
        if key not in seen:
            seen.add(key)
            unique_rows.append(row)
    return unique_rows[:6]


def _format_comparison_table(
    rows: List[Tuple[str, str, str]],
    *,
    col_a: str,
    col_b: str,
) -> str:
    if not rows:
        return ""
    lines = [
        "**Tableau comparatif**",
        "",
        f"| Aspect | {col_a} | {col_b} |",
        "| --- | --- | --- |",
    ]
    for aspect, value_a, value_b in rows:
        lines.append(f"| {aspect} | {value_a} | {value_b} |")
    return "\n".join(lines)


def _build_comparison_summary(
    differences: List[str],
    *,
    year_a: int,
    year_b: int,
    topic_label: str,
    bullets_a: List[str],
    bullets_b: List[str],
) -> str:
    if differences:
        summary_parts = [differences[0].rstrip(".")]
        if len(differences) > 1:
            summary_parts.append(differences[1].rstrip("."))
        return ". ".join(summary_parts) + "."

    if bullets_a and bullets_b:
        return (
            f"Entre {year_a} et {year_b}, les extraits {topic_label} mettent en évidence des dispositions "
            f"distinctes dans chaque loi de finances ; le détail par article figure ci-dessous."
        )
    if bullets_a or bullets_b:
        missing = year_b if bullets_a and not bullets_b else year_a
        return (
            f"Les extraits consultés sont plus complets pour {year_a if bullets_a else year_b} "
            f"que pour {missing} ; la comparaison reste partielle."
        )
    return (
        f"Les textes indexés ne permettent pas de formuler un résumé fiable sur l'évolution "
        f"de {topic_label} entre {year_a} et {year_b}."
    )


def _format_year_section(year: int, bullets: List[str]) -> List[str]:
    lines = [f"**Loi de finances {year}**"]
    if bullets:
        lines.extend(f"• {b}" for b in bullets)
    else:
        lines.append("• Aucun extrait pertinent retrouvé pour ce thème dans cette année.")
    return lines


def build_finance_comparison_answer(
    facts: LegalFacts,
    question: str,
    articles: List[Dict[str, Any]],
    *,
    intent: Optional[Dict[str, Any]] = None,
) -> str:
    """Réponse comparative structurée entre deux lois de finances ou plus."""
    if intent is None:
        from Query_assistant import detect_intent
        intent = detect_intent(question)

    years = sorted(intent.get("years") or [])
    if len(years) < 2:
        years = sorted({int(y) for y in _YEAR_RE.findall(question or "")})
    if len(years) < 2:
        from investment_engine.finance_synthesis import build_finance_structured_answer
        return build_finance_structured_answer(facts, question, articles)

    topic_label, topic_tag, topic_filter = _comparison_topic(question, intent)
    year_a, year_b = years[0], years[-1]
    by_year = _group_by_year(articles, years)

    bullets_a = _year_bullets(by_year.get(year_a, []), topic_filter=topic_filter)
    bullets_b = _year_bullets(by_year.get(year_b, []), topic_filter=topic_filter)

    text_a = _combined_year_text(by_year.get(year_a, []), topic_filter=topic_filter)
    text_b = _combined_year_text(by_year.get(year_b, []), topic_filter=topic_filter)

    diff_fn = _comparison_diff_fn(
        topic_tag, year_a=year_a, year_b=year_b, topic_label=topic_label,
    )
    differences = diff_fn(text_a, text_b)[:5]
    table_rows = _build_finance_comparison_table_rows(
        year_a=year_a,
        year_b=year_b,
        text_a=text_a,
        text_b=text_b,
        bullets_a=bullets_a,
        bullets_b=bullets_b,
        topic_tag=topic_tag,
    )
    col_a = f"Loi de finances {year_a}"
    col_b = f"Loi de finances {year_b}"
    summary = _build_comparison_summary(
        differences,
        year_a=year_a,
        year_b=year_b,
        topic_label=topic_label,
        bullets_a=bullets_a,
        bullets_b=bullets_b,
    )

    intro = (
        f"Comparaison **{topic_label}** entre la loi de finances {year_a} "
        f"et la loi de finances {year_b}, d'après les extraits consultés."
    )

    if not bullets_a and not bullets_b:
        intro = (
            f"Les textes indexés ne contiennent pas d'extrait suffisamment précis sur **{topic_label}** "
            f"pour comparer {year_a} et {year_b}."
        )

    parts = [
        "### Réponse",
        "",
        intro,
        "",
    ]
    table_block = _format_comparison_table(table_rows, col_a=col_a, col_b=col_b)
    if table_block:
        parts.extend([table_block, ""])
    parts.extend([
        "**Résumé**",
        "",
        summary,
        "",
        *_format_year_section(year_a, bullets_a),
        "",
        *_format_year_section(year_b, bullets_b),
    ])

    return "\n".join(parts).strip()
