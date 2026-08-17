# Ticket : cumul multi-corpus (exportatrice + ZDR + LF + loi investissement)

**Statut :** correctif intent/routing appliqué — 2026-07-28  
**Reranker :** gelé (CHUNK_ONLY validé)

---

## Symptôme

Question longue sur le **cumul** loi investissement + LF 2025/2026 pour entreprise exportatrice en ZDR.

Réponse obtenue : tableau LF 2025 vs 2026, TVA, véhicules, travailleuses agricoles.

Verbose : `pipeline_mode: compare_legal`, `renderer: dual_comparison_renderer`, `finance_summary` vide malgré `rich_extraction` rempli.

---

## Cause racine (4 niveaux)

### 1. Intent — fausse comparaison inter-années

La présence de **2025** et **2026** déclenchait :

- `is_comparison = True`
- `is_year_comparison = True`
- `extraction.mode = compare_legal`
- `is_finance_comparison_question = True` → tableau LF 2025 vs 2026

La question ne compare **pas** deux exercices : elle cite **deux corpus LF** dans un problème de **cumul**.

### 2. Renderer — dual_comparison au lieu de multi-agent

`compare_legal` bloquait le routeur multi-agents (`should_use_multi_agent_router` → False).

Le pipeline finance comparative prenait le relais au lieu du **KnowledgeGraph** (harmonize + zdr_cumul / cumul_possible).

### 3. finance_summary vide

`extract_legal_facts` ne remplissait pas toujours les buckets ; `rich_extraction` oui.

Le garde-fou `finance_agent` (corrigé précédemment) et l'absence de sync `rich_extraction → LegalFacts` laissaient `finance_summary` vide en verbose.

### 4. Retrieval non orienté

Sans enrichissement de requête, le retrieval finance ramenait des chunks LF génériques (TVA, véhicules) au lieu de décret 389 / loi investissement / export / ZDR.

---

## Correctifs appliqués

| Fichier | Changement |
|---------|------------|
| `knowledge/cumulative_benefits.py` | **Nouveau** — `is_cumulative_benefits_question`, enrichissement retrieval |
| `knowledge/comparison_extraction.py` | Exclure cumul de `is_year_comparison` / `is_legal_comparison_question` |
| `investment_engine/query_extraction.py` | Cumul → `finance_general` (pas `compare_legal`) |
| `Query_assistant.detect_intent` | `is_comparison=False` si cumul ; flag `is_cumulative_benefits` |
| `investment_engine/agents/router.py` | Multi-agent forcé pour cumul ; requête enrichie |
| `finance_comparison_synthesis.py` | Pas de tableau annuel si cumul |
| `response_intent.py` | Intent `advantages` / rubrics (pas table) |
| `finance_agent.py` | Sync `rich_extraction` → `LegalFacts` |

---

## Tests

```bash
python -m unittest test_cumulative_benefits_routing.py -v
```

---

## Prochaines étapes (hors scope immédiat)

- Valider retrieval end-to-end (présence décret 389, art. 19-21) sur la question réelle
- Renderer dédié `cumulative_advantages_renderer` si le KnowledgeGraph multi-agent reste trop générique
- Benchmark 100–200 questions incluant cumuls multi-corpus
