# Baseline Summary (offline)

- Generated: `2026-08-06T19:58:13.684730+00:00`
- Samples: **8**
- Success: **8** / 8 (100.0%)

## Visual summaries

- Planner success   `████████████████████` 100.0%
- Hybrid Recall@5   `██████████████░░░░░░` 0.6792
- CrossEncoder gain `██████████░░░░░░░░░░` ΔMRR=0.0000

### Latency distribution (ms)

- `<10`: 8 `████████████`
- `[10,50)`: 0 `░░░░░░░░░░░░`
- `[50,100)`: 0 `░░░░░░░░░░░░`
- `[100,500)`: 0 `░░░░░░░░░░░░`
- `[500,2000)`: 0 `░░░░░░░░░░░░`
- `[2000,10000)`: 0 `░░░░░░░░░░░░`
- `>=10000`: 0 `░░░░░░░░░░░░`

### Failure distribution

- _(none)_

## Aggregate metrics

### planner

| Metric | Value |
|---|---|
| `n` | 8 |
| `domain_match_rate` | 1.0000 |
| `cadre_match_rate` | 1.0000 |
| `avg_tag_coverage` | 1.0000 |
| `avg_derived_len` | 93.6250 |
| `avg_planner_latency_ms` | 1.0000 |
| `primary_preserved_rate` | 1.0000 |

### hybrid

| Metric | Value |
|---|---|
| `n` | 8 |
| `recall@1` | 0.3271 |
| `recall@3` | 0.6792 |
| `recall@5` | 0.6792 |
| `recall@10` | 0.6792 |
| `precision@5` | 0.6771 |
| `mrr` | 1.0000 |
| `hit_rate@5` | 1.0000 |
| `hit_rate@10` | 1.0000 |
| `top1_accuracy` | 1.0000 |
| `top3_accuracy` | 1.0000 |
| `avg_rrf_score` | 0.0447 |
| `avg_retrieval_score` | 0.0447 |
| `hybrid_latency_ms` | 2.0000 |
| `n_retrieved` | 3.1250 |
| `collection_match_rate` | 1.0000 |

### rerank

| Metric | Value |
|---|---|
| `n` | 8 |
| `mrr_before` | 1.0000 |
| `mrr_after` | 1.0000 |
| `mrr_improvement` | 0.0000 |
| `top1_before` | 1.0000 |
| `top1_after` | 1.0000 |
| `top3_before` | 1.0000 |
| `top3_after` | 1.0000 |
| `avg_rerank_score` | 0.7938 |
| `after_recall@5` | 0.6792 |
| `after_precision@5` | 0.6771 |
| `hybrid_latency_ms` | 2.0000 |

### llm

| Metric | Value |
|---|---|
| `n` | 8 |
| `expected_article_used_rate` | 1.0000 |
| `avg_context_coverage` | 0.9750 |
| `avg_lexical_coverage` | 1.0000 |
| `avg_answer_length` | 0.0000 |
| `hallucination_rate` | 0.0000 |
| `avg_citation_coverage` | n/a |
| `avg_llm_latency_ms` | 0.5000 |
| `answer_present_rate` | 0.0000 |

### latency

| Metric | Value |
|---|---|
| `avg_planner_ms` | 1.0000 |
| `avg_hybrid_ms` | 2.0000 |
| `avg_total_ms` | 3.5000 |
| `n` | 8 |

## Tables

### Top failing domains

- _(none)_

### Top failing legal themes

- _(none)_

### Most frequent missing articles

- _(none)_

### Most frequent wrongly retrieved articles

- `2099-999`: 8

**Average first relevant rank (after CE):** `1.0000`

## Per-question detail

### `pme_fiscal_advantages` — PASS

- **Question:** Quels sont les avantages fiscaux pour les PME ?
- **derived_search_query:** `Quels sont les avantages fiscaux pour les PME ? pme avantages fiscaux exonération`
- **Domain:** `finance` (expected `finance`)
- **Cadre:** `business_fiscal` (expected `business_fiscal`)
- **Collections:** `['lois_finances_tn', 'lois_finances_tn', 'lois_finances_tn', 'lois_finances_tn']`
- **Before rerank:** `['2025-37', '2025-33', '2024-33', '2099-999']`
- **After rerank:** `['2025-33', '2025-37', '2024-33', '2099-999']`
- **Expected:** `['2025-33', '2025-37', '2024-33']`
- **Recall@5:** 0.6000 · **MRR(CE):** 1.0000 · **Hit@5:** 1.0000 · **CE ΔMRR:** 0.0000
- **LLM context ids:** `['2025-33', '2025-37']`

### `pme_newly_created` — PASS

- **Question:** Quels sont les avantages fiscaux accordés aux PME nouvellement créées ?
- **derived_search_query:** `Quels sont les avantages fiscaux accordés aux PME nouvellement créées ? pme nouvellement créées exonération`
- **Domain:** `finance` (expected `finance`)
- **Cadre:** `business_fiscal` (expected `business_fiscal`)
- **Collections:** `['lois_finances_tn', 'lois_finances_tn', 'lois_finances_tn']`
- **Before rerank:** `['2024-33', '2025-33', '2099-999']`
- **After rerank:** `['2025-33', '2024-33', '2099-999']`
- **Expected:** `['2025-33', '2024-33']`
- **Recall@5:** 0.6667 · **MRR(CE):** 1.0000 · **Hit@5:** 1.0000 · **CE ΔMRR:** 0.0000
- **LLM context ids:** `['2025-33', '2024-33']`

### `tva_taux_reduit` — PASS

- **Question:** Quel est le taux réduit de TVA applicable ?
- **derived_search_query:** `Quel est le taux réduit de TVA applicable ? tva taux réduit`
- **Domain:** `finance` (expected `finance`)
- **Cadre:** `vat` (expected `vat`)
- **Collections:** `['lois_finances_tn', 'lois_finances_tn', 'lois_finances_tn']`
- **Before rerank:** `['2025-63', '2024-63', '2099-999']`
- **After rerank:** `['2024-63', '2025-63', '2099-999']`
- **Expected:** `['2024-63', '2025-63']`
- **Recall@5:** 0.6667 · **MRR(CE):** 1.0000 · **Hit@5:** 1.0000 · **CE ΔMRR:** 0.0000
- **LLM context ids:** `['2024-63', '2025-63']`

### `investor_foreign_fiscal` — PASS

- **Question:** Je suis un investisseur étranger, quels sont les avantages fiscaux ?
- **derived_search_query:** `Je suis un investisseur étranger, quels sont les avantages fiscaux ? investisseur avantages fiscaux`
- **Domain:** `finance` (expected `finance`)
- **Cadre:** `business_fiscal` (expected `business_fiscal`)
- **Collections:** `['lois_finances_tn', 'lois_finances_tn', 'lois_finances_tn']`
- **Before rerank:** `['2025-18', '2025-17', '2099-999']`
- **After rerank:** `['2025-17', '2025-18', '2099-999']`
- **Expected:** `['2025-17', '2025-18']`
- **Recall@5:** 0.5000 · **MRR(CE):** 1.0000 · **Hit@5:** 1.0000 · **CE ΔMRR:** 0.0000
- **LLM context ids:** `['2025-17', '2025-18']`

### `zdr_regional_prime` — PASS

- **Question:** Quelles sont les primes de développement régional pour un projet industriel ?
- **derived_search_query:** `Quelles sont les primes de développement régional pour un projet industriel ? développement régional prime ZDR`
- **Domain:** `investment` (expected `investment`)
- **Cadre:** `investment` (expected `investment`)
- **Collections:** `['investment', 'investment', 'investment']`
- **Before rerank:** `['2017-389', '2025-3', '2099-999']`
- **After rerank:** `['2025-3', '2017-389', '2099-999']`
- **Expected:** `['art_3', '2017-389']`
- **Recall@5:** 0.6667 · **MRR(CE):** 1.0000 · **Hit@5:** 1.0000 · **CE ΔMRR:** 0.0000
- **LLM context ids:** `['2025-3', '2017-389']`

### `export_incentives` — PASS

- **Question:** Quels avantages fiscaux pour une entreprise totalement exportatrice ?
- **derived_search_query:** `Quels avantages fiscaux pour une entreprise totalement exportatrice ? export totally exportatrice avantages fiscaux`
- **Domain:** `finance` (expected `finance`)
- **Cadre:** `business_fiscal` (expected ``)
- **Collections:** `['lois_finances_tn', 'lois_finances_tn', 'lois_finances_tn']`
- **Before rerank:** `['2024-20', '2025-20', '2099-999']`
- **After rerank:** `['2025-20', '2024-20', '2099-999']`
- **Expected:** `['2025-20', '2024-20']`
- **Recall@5:** 0.6667 · **MRR(CE):** 1.0000 · **Hit@5:** 1.0000 · **CE ΔMRR:** 0.0000
- **LLM context ids:** `['2025-20', '2024-20']`

### `exchange_compte_devises` — PASS

- **Question:** Puis-je ouvrir un compte en devises en Tunisie ?
- **derived_search_query:** `Puis-je ouvrir un compte en devises en Tunisie ? compte en devises code des changes`
- **Domain:** `exchange` (expected `exchange`)
- **Cadre:** `exchange` (expected `exchange`)
- **Collections:** `['exchange', 'exchange', 'exchange']`
- **Before rerank:** `['2025-15', '2025-1', '2099-999']`
- **After rerank:** `['2025-1', '2025-15', '2099-999']`
- **Expected:** `['art_1', 'art_15']`
- **Recall@5:** 1.0000 · **MRR(CE):** 1.0000 · **Hit@5:** 1.0000 · **CE ΔMRR:** 0.0000
- **LLM context ids:** `['2025-1', '2025-15']`

### `is_corporate_tax` — PASS

- **Question:** Quel est le régime de l'impôt sur les sociétés pour les entreprises ?
- **derived_search_query:** `Quel est le régime de l'impôt sur les sociétés pour les entreprises ? impôt sur les sociétés IS`
- **Domain:** `finance` (expected `finance`)
- **Cadre:** `business_fiscal` (expected `business_fiscal`)
- **Collections:** `['lois_finances_tn', 'lois_finances_tn', 'lois_finances_tn']`
- **Before rerank:** `['2024-37', '2025-37', '2099-999']`
- **After rerank:** `['2025-37', '2024-37', '2099-999']`
- **Expected:** `['2025-37', '2024-37']`
- **Recall@5:** 0.6667 · **MRR(CE):** 1.0000 · **Hit@5:** 1.0000 · **CE ΔMRR:** 0.0000
- **LLM context ids:** `['2025-37', '2024-37']`
