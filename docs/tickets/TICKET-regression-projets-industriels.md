# Ticket : régression « projets industriels » (CHUNK_ONLY)

**Statut :** ouvert — audit ciblé, hors scope merge CHUNK_ONLY  
**Date :** 2026-07-28  
**Mode production :** `RERANK_PASSAGE_MODE = "CHUNK_ONLY"` (conservé)

---

## Contexte

Lors de la validation pipeline (52 questions), **une seule régression confirmée** en pairwise :

> **Les projets industriels bénéficient-ils d'aides ?**

| Mode | Qualité orchestrateur |
|------|----------------------|
| FULL | OK |
| CHUNK_ONLY | KO (`fallback insuffisant`) |

Ce n'est **pas** un problème global de retrieval (hybrid, BM25, RRF, embeddings, chunking, BGE inchangés).

C'est un **cas limite** : question générale d'incitations sectorielles, à l'opposé de la question PME ultra-ciblée où CHUNK_ONLY excelle.

---

## Hypothèse initiale

Pour les questions **générales** (« aides », « incitations », « projets industriels »), le champ **`theme`** du passage FULL peut apporter un signal lexical utile au reranker BGE :

- le `chunk_text` peut être juridique/formel sans le mot « industriel » ;
- le `theme` (résumé d'indexation) peut contenir « projet industriel », « prime », « aide » ;
- en CHUNK_ONLY, ce signal disparaît → reranking différent → contexte LLM/renderer différent.

## Résultats audit (2026-07-28)

Script exécuté : `python scripts/audit_industrial_regression.py`  
Artefact : `scripts/audit_industrial_regression.json`

### Ce n'est PAS une régression retrieval massive

| | FULL | CHUNK_ONLY |
|--|------|------------|
| Qualité réponse | OK | KO (fallback) |
| Articles envoyés au LLM | 10 | 10 |
| **Overlap** | — | **9/10 identiques** |
| Perdu | — | `DEC2017_2017_389_ART13` |
| Gagné | — | `investment_2016-71_Art. 4` |

Les deux modes récupèrent surtout des **articles du décret d'application 2017-389** (loi investissement), avec des scores rerank très bas (~0.04 max). Le hybrid retrieval n'est pas en cause.

### Le theme n'explique pas directement le déclassement

Sur le top-15 articles dédupliqués : **0 cas** où le theme contient « industriel » alors que le chunk non.  
Les champs `theme` des articles en tête sont souvent des fragments procéduraux sans lien lexical avec « projet industriel ».

→ L'hypothèse « theme = signal utile pour questions générales » est **peu soutenue** sur ce cas précis.

### Cause probable : synthèse / renderer (aval du reranker)

- **FULL** produit : *« primes, aides ou incitations pour projets de type « projet industriel » »* + primes régionales, PME…
- **CHUNK_ONLY** produit : *« Les textes retrouvés ne contiennent pas d'information… »* (fallback `investment_finance_synthesis.py`)

Même corpus quasi identique, mais **léger réordonnancement** + remplacement Art. 13 → Art. 4 (loi investissement) suffit à faire échouer `extract_investment_finance_content()` → `_has_any_advantage()` = false → fallback.

La question contient « industriel » → `_detect_finance_project_type()` cible le profil industriel, mais l'extraction d'avantages depuis les chunks du décret est **fragile** (ordre-sensible, seuil heuristique).

### Piste de correction (ticket futur, hors merge CHUNK_ONLY)

**Appliqué (2026-07-28)** — correctif minimal dans `finance_agent.py` :

```python
has_exploitable_content = (
    has_exploitable_legal_facts(legal_facts)
    or _has_any_advantage(rich_extraction)
)
```

Tests : `test_finance_agent.py`, `test_synthesis_industrial_regression.py`

---

## Périmètre

### In scope
- Comparaison FULL vs CHUNK_ONLY sur cette question
- Analyse theme vs chunk sur le top reranké
- Éventuel mode hybride futur : `TITLE_CHUNK` ou `CLEAN_THEME_CHUNK` **uniquement** pour questions générales (ticket séparé, pas maintenant)

### Out of scope (gelés)
- BM25, hybrid search, embeddings, chunking, BGE, RRF
- Retour global à FULL

---

## Commandes

```bash
python scripts/audit_industrial_regression.py
python scripts/compare_failures_full.py   # pairwise sur les 7 échecs initiaux
```

Artefacts : `scripts/audit_industrial_regression.json`

---

## Critères de clôture

- [ ] Cause racine documentée (theme utile / articles perdus / renderer)
- [ ] Décision : accepter la régression | router vers TITLE_CHUNK pour ce type | corriger themes erronés en amont
- [ ] Cas ajouté au benchmark élargi (100–200 questions)

---

## Lien avec roadmap

1. **Merge CHUNK_ONLY** — validé (F1 +25, PME résolu, 1/52 régression)
2. **Ce ticket** — cas limite incitations générales
3. **Prochain** — corriger themes erronés (photovoltaïque, etc.)
4. **Prochain** — benchmark 100–200 questions
