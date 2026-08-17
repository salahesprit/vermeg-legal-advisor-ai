# Audit final — correctifs fusion / render

Date : 2026-07-28  
Périmètre : harmonize, fact_fusion, render, base (+ detect_intent années LF uniquement).  
Gelé : retrieval, reranker, BM25, hybrid search, RRF, embeddings, chunking, indexation, extraction PDF.

---

## Fichiers modifiés

| Fichier | Rôle |
|---------|------|
| `investment_engine/agents/fact_fusion.py` | Dédup globale, résolution article, finalize, cumul enrichi |
| `investment_engine/agents/harmonize.py` | Appel `finalize_knowledge_for_render` |
| `investment_engine/agents/render.py` | Renderer corrigé (avantages, blocs article, sources uniques) |
| `investment_engine/agents/base.py` | (inchangé cette passe — structures KG déjà présentes) |
| `Query_assistant.py` | `_extract_fiscal_years` — exclusion 2016-71 / 2017-389 |
| `test_fusion_render_fixes.py` | Nouveaux tests ciblés |

---

## Bugs — cause racine — correctif

### 1. Avantages incomplets

**Cause** : `_render_enriched_fact` retournait `[]` pour tout avantage sans `description` (ligne `elif section == "advantage": return []`), après avoir filtré les faits sans source dans des blocs `_sans_article_`.

**Correctif** : conserver le titre même sans description ; afficher les orphelins via `advantage_tiers` ; limite portée à 20 faits par bloc.

### 2. Bloc `_sans_article_`

**Cause** : `_assign_fact` créait un bucket `_sans_article_` quand `primary_source()` était vide.

**Correctif** : `_resolve_article_key()` cherche toutes les sources + fallback articles index ; pas de bloc si clé invalide ; filtre `_INVALID_ARTICLE_REFS`.

### 3–4. Doublons obligations / limites

**Cause** : même fait dans `domain_views` + `regulatory_obligations` sans passe finale.

**Correctif** : `dedupe_fact_list()` sur clé sémantique `(label, nature, description)` avec fusion des sources ; appelée dans `finalize_knowledge_for_render` et sections globales du renderer.

### 5. Conditions du cumul génériques

**Cause** : texte fixe sans extraction des faits du graphe.

**Correctif** : `_synthesize_cumul_eligibility()` depuis traits projet, conditions domaine, sources (2016-71, 2017-389, code des changes) ; réponse courte « Oui. » pour questions de cumul.

### 6. Faux avertissements 2016 / 2017

**Cause** : `YEAR_RE` capturait `2016` et `2017` dans `2016-71` / `2017-389`.

**Correctif** : `_extract_fiscal_years()` dans `detect_intent` — exclusion des années composant un numéro de loi/décret sauf mention LF explicite.

### 7. Priorisation sans perte

**Cause** : le renderer ne montrait que le premier tier ou un seul bloc article.

**Correctif** : blocs article + tiers pour orphelins ; tous les présentables (`score >= 0.35` ou `question_match`).

### 8. Sources dupliquées

**Cause** : sources inline sur chaque fait + section globale.

**Correctif** : `show_sources=False` dans les faits ; section Sources unique en bas de chaque bloc article.

### 9. Déduplication finale inter-domaines

**Correctif** : `finalize_knowledge_for_render()` déduplique avantages, conditions, obligations, limites, recommandations.

---

## Tests — 39/39 OK

```bash
python -m unittest test_fusion_render_fixes.py test_knowledge_graph_production.py test_knowledge_fusion.py test_fact_dedupe.py test_finance_agent.py test_synthesis_industrial_regression.py -v
```

Couverture nouvelle :
- absence de `_sans_article_`
- 5 primes affichées
- obligations / limites dédupliquées
- cumul avec éligibilité synthétisée
- années 2016/2017 exclues des années LF
- réponse cumul commençant par « Oui »

---

## Impact pipeline

```
Retrieval → Reranker → Router → Agents → Knowledge Graph → Fusion → Renderer
                                              ↑ inchangé      ↑ corrigé
```

Aucun impact sur les articles récupérés, scores reranker, ni collections interrogées (sauf suppression du faux warning stderr).
