# Baseline Summary (live)

- Generated: `2026-08-06T20:04:20.557097+00:00`
- Samples: **8**
- Success: **0** / 8 (0.0%)

## Visual summaries

- Planner success   `██░░░░░░░░░░░░░░░░░░` 12.5%
- Hybrid Recall@5   `███░░░░░░░░░░░░░░░░░` 0.1500
- CrossEncoder gain `███████████░░░░░░░░░` ΔMRR=0.1198

### Latency distribution (ms)

- `<10`: 0 `░░░░░░░░░░░░`
- `[10,50)`: 0 `░░░░░░░░░░░░`
- `[50,100)`: 0 `░░░░░░░░░░░░`
- `[100,500)`: 0 `░░░░░░░░░░░░`
- `[500,2000)`: 0 `░░░░░░░░░░░░`
- `[2000,10000)`: 0 `░░░░░░░░░░░░`
- `>=10000`: 8 `████████████`

### Failure distribution

- **Planner routing error**: 7 `██████████░░`
- **Hybrid retrieval miss**: 1 `██░░░░░░░░░░`

## Aggregate metrics

### planner

| Metric | Value |
|---|---|
| `n` | 8 |
| `domain_match_rate` | 0.8750 |
| `cadre_match_rate` | 0.1250 |
| `avg_tag_coverage` | 0.7708 |
| `avg_derived_len` | 77.8750 |
| `avg_planner_latency_ms` | 249.4110 |
| `primary_preserved_rate` | 1.0000 |

### hybrid

| Metric | Value |
|---|---|
| `n` | 8 |
| `recall@1` | 0.0417 |
| `recall@3` | 0.1500 |
| `recall@5` | 0.1500 |
| `recall@10` | 0.1500 |
| `precision@5` | 0.1437 |
| `mrr` | 0.3125 |
| `hit_rate@5` | 0.5000 |
| `hit_rate@10` | 0.5000 |
| `top1_accuracy` | 0.1250 |
| `top3_accuracy` | 0.5000 |
| `avg_rrf_score` | 0.0300 |
| `avg_retrieval_score` | 0.0300 |
| `hybrid_latency_ms` | 44045.9538 |
| `n_retrieved` | 5.0000 |
| `collection_match_rate` | 0.8750 |

### rerank

| Metric | Value |
|---|---|
| `n` | 8 |
| `mrr_before` | 0.3125 |
| `mrr_after` | 0.4323 |
| `mrr_improvement` | 0.1198 |
| `top1_before` | 0.1250 |
| `top1_after` | 0.2500 |
| `top3_before` | 0.5000 |
| `top3_after` | 0.6250 |
| `avg_rerank_score` | 0.2795 |
| `after_recall@5` | 0.2833 |
| `after_precision@5` | 0.2000 |
| `hybrid_latency_ms` | 44045.9538 |

### llm

| Metric | Value |
|---|---|
| `n` | 8 |
| `expected_article_used_rate` | 0.6250 |
| `avg_context_coverage` | 0.2833 |
| `avg_lexical_coverage` | 0.7500 |
| `avg_answer_length` | 0.0000 |
| `hallucination_rate` | 0.0000 |
| `avg_citation_coverage` | n/a |
| `avg_llm_latency_ms` | 0.0000 |
| `answer_present_rate` | 0.0000 |

### latency

| Metric | Value |
|---|---|
| `avg_planner_ms` | 249.4110 |
| `avg_hybrid_ms` | 44045.9538 |
| `avg_total_ms` | 44297.3489 |
| `n` | 8 |

## Tables

### Top failing domains

- `finance`: 6
- `investment`: 1
- `exchange`: 1

### Top failing legal themes

- `avantages fiscaux`: 3
- `pme`: 2
- `exonération`: 2
- `nouvellement créées`: 1
- `tva`: 1
- `taux réduit`: 1
- `investisseur`: 1
- `développement régional`: 1
- `prime`: 1
- `ZDR`: 1
- `export`: 1
- `totally exportatrice`: 1
- `compte en devises`: 1
- `code des changes`: 1
- `impôt sur les sociétés`: 1

### Most frequent missing articles

- `2025-18`: 1
- `2025-17`: 1
- `2017-389`: 1
- `2025-20`: 1
- `2024-20`: 1
- `art_1`: 1

### Most frequent wrongly retrieved articles

- `2022-25`: 3
- `2024-31`: 2
- `2025-37`: 2
- `2022-52`: 2
- `2026-46`: 1
- `2023-59`: 1
- `2023-34`: 1
- `2022-62`: 1
- `2026-83`: 1
- `2023-70`: 1
- `2024-23`: 1
- `2023-47`: 1
- `2022-71`: 1
- `2016-19`: 1
- `2017-45`: 1

**Average first relevant rank (after CE):** `2.8333`

## Per-question detail

### `pme_fiscal_advantages` — FAIL

- **Question:** Quels sont les avantages fiscaux pour les PME ?
- **derived_search_query:** `Quels sont les avantages fiscaux pour les PME ? dispositions applicables`
- **Domain:** `finance` (expected `finance`)
- **Cadre:** `unknown` (expected `business_fiscal`)
- **Collections:** `['lois_finances_tn_2023', 'lois_finances_tn_2024', 'lois_finances_tn_2026', 'lois_finances_tn_2022', 'lois_finances_tn_2026']`
- **Before rerank:** `['2023-47', '2024-37', '2026-63', '2022-52', '2026-55']`
- **After rerank:** `['2022-25', '2023-37', '2025-37', '2024-31', '2023-33', '2022-52', '2026-63', '2024-37', '2023-69', '2024-29', '2023-46', '2026-77', '2026-28', '2021-19', '2026-83']`
- **Expected:** `['2025-33', '2025-37', '2024-33']`
- **Recall@5:** 0.2000 · **MRR(CE):** 0.5000 · **Hit@5:** 1.0000 · **CE ΔMRR:** 0.0000
- **LLM context ids:** `['2022-25', '2023-37', '2025-37', '2024-31', '2023-33', '2026-77', '2026-63', '2026-28']`
- **Failure:** **Planner routing error** — expected_cadre != plan.cadre_key

### `pme_newly_created` — FAIL

- **Question:** Quels sont les avantages fiscaux accordés aux PME nouvellement créées ?
- **derived_search_query:** `Quels sont les avantages fiscaux accordés aux PME nouvellement créées ? dispositions applicables`
- **Domain:** `finance` (expected `finance`)
- **Cadre:** `unknown` (expected `business_fiscal`)
- **Collections:** `['lois_finances_tn_2024', 'lois_finances_tn_2024', 'lois_finances_tn_2021', 'lois_finances_tn_2026', 'lois_finances_tn_2026']`
- **Before rerank:** `['2024-29', '2024-37', '2021-19', '2026-83']`
- **After rerank:** `['2022-25', '2025-37', '2023-33', '2024-31', '2022-52', '2021-19', '2022-22', '2024-37', '2026-77', '2024-29', '2023-46', '2026-28', '2023-45', '2026-63', '2023-48']`
- **Expected:** `['2025-33', '2024-33']`
- **Recall@5:** 0.0000 · **MRR(CE):** 0.3333 · **Hit@5:** 0.0000 · **CE ΔMRR:** 0.3333
- **LLM context ids:** `['2022-25', '2026-77', '2024-31', '2025-37', '2023-33', '2026-28', '2022-52', '2021-19', '2024-29']`
- **Failure:** **Planner routing error** — expected_cadre != plan.cadre_key

### `tva_taux_reduit` — FAIL

- **Question:** Quel est le taux réduit de TVA applicable ?
- **derived_search_query:** `Quel est le taux réduit de TVA applicable ?`
- **Domain:** `finance` (expected `finance`)
- **Cadre:** `unknown` (expected `vat`)
- **Collections:** `['lois_finances_tn_2022', 'lois_finances_tn_2023', 'lois_finances_tn_2026', 'lois_finances_tn_2026', 'lois_finances_tn_2022']`
- **Before rerank:** `['2022-63', '2023-24', '2026-46', '2026-47']`
- **After rerank:** `['2022-63', '2026-46', '2023-59', '2023-34', '2022-62', '2023-24', '2022-32', '2026-47', '2026-75', '2021-25', '2024-50', '2024-38', '2022-49', '2026-80', '2022-41']`
- **Expected:** `['2024-63', '2025-63']`
- **Recall@5:** 0.3333 · **MRR(CE):** 1.0000 · **Hit@5:** 1.0000 · **CE ΔMRR:** 0.0000
- **LLM context ids:** `['2022-63', '2026-46', '2023-24', '2026-47', '2023-59', '2022-62', '2022-32', '2023-34', '2026-75']`
- **Failure:** **Planner routing error** — expected_cadre != plan.cadre_key

### `investor_foreign_fiscal` — FAIL

- **Question:** Je suis un investisseur étranger, quels sont les avantages fiscaux ?
- **derived_search_query:** `Je suis un investisseur étranger, quels sont les avantages fiscaux ? dispositions applicables Tunisien résidant à l'étranger`
- **Domain:** `finance` (expected `finance`)
- **Cadre:** `unknown` (expected `business_fiscal`)
- **Collections:** `['lois_finances_tn_2026', 'lois_finances_tn_2020', 'lois_finances_tn_2026', 'lois_finances_tn_2026', 'lois_finances_tn_2026']`
- **Before rerank:** `['2026-83', '2020-57', '2026-104', '2026-52', '2026-55']`
- **After rerank:** `['2026-83', '2023-70', '2024-23', '2023-47', '2022-71', '2020-57', '2026-82', '2024-24', '2023-33', '2026-55', '2026-104', '2024-37', '2022-22', '2022-52', '2023-50']`
- **Expected:** `['2025-17', '2025-18']`
- **Recall@5:** 0.0000 · **MRR(CE):** 0.0000 · **Hit@5:** 0.0000 · **CE ΔMRR:** 0.0000
- **LLM context ids:** `['2026-83', '2023-70', '2024-23', '2023-47', '2022-71', '2020-57', '2026-82', '2024-24', '2023-33']`
- **Failure:** **Planner routing error** — expected_cadre != plan.cadre_key

### `zdr_regional_prime` — FAIL

- **Question:** Quelles sont les primes de développement régional pour un projet industriel ?
- **derived_search_query:** `Quelles sont les primes de développement régional pour un projet industriel ?`
- **Domain:** `finance` (expected `investment`)
- **Cadre:** `unknown` (expected `investment`)
- **Collections:** `['lois_finances_tn_2024', 'investment_decrets', 'investment_law', 'investment_decrets', 'investment_decrets']`
- **Before rerank:** `['2024-47', '2017-3', '2016-19', '2017-5', '2024-1']`
- **After rerank:** `['2016-19', '2017-3', '2017-45', '2024-1', '2017-5', '2017-21', '2017-13', '2017-8', '2016-33', '2017-17', '2026-44', '2017-27', '2020-58', '2016-4', '2026-77']`
- **Expected:** `['art_3', '2017-389']`
- **Recall@5:** 0.3333 · **MRR(CE):** 0.5000 · **Hit@5:** 1.0000 · **CE ΔMRR:** 0.0000
- **LLM context ids:** `['2016-19', '2017-3', '2017-45', '2024-1', '2017-5', '2017-21', '2017-13', '2017-8', '2016-33', '2017-17']`
- **Failure:** **Planner routing error** — expected_domain not in plan.domains

### `export_incentives` — FAIL

- **Question:** Quels avantages fiscaux pour une entreprise totalement exportatrice ?
- **derived_search_query:** `Quels avantages fiscaux pour une entreprise totalement exportatrice ? dispositions applicables`
- **Domain:** `finance` (expected `finance`)
- **Cadre:** `unknown` (expected ``)
- **Collections:** `['lois_finances_tn_2023', 'lois_finances_tn_2022', 'lois_finances_tn_2022', 'lois_finances_tn_2026', 'investment_decrets']`
- **Before rerank:** `['2023-37', '2022-25', '2026-83', '2017-7']`
- **After rerank:** `['2022-25', '2023-37', '2023-49', '2022-52', '2025-37', '2023-69', '2023-48', '2024-37', '2026-74', '2023-46', '2023-33', '2021-15', '2023-47', '2026-83', '2025-14']`
- **Expected:** `['2025-20', '2024-20']`
- **Recall@5:** 0.0000 · **MRR(CE):** 0.0000 · **Hit@5:** 0.0000 · **CE ΔMRR:** 0.0000
- **LLM context ids:** `['2022-25', '2023-37', '2023-49', '2022-52', '2026-74', '2025-37', '2020-56', '2023-69', '2023-48']`
- **Failure:** **Hybrid retrieval miss** — no expected article in hybrid/CE/LLM pools

### `exchange_compte_devises` — FAIL

- **Question:** Puis-je ouvrir un compte en devises en Tunisie ?
- **derived_search_query:** `Puis-je ouvrir un compte en devises en Tunisie ?`
- **Domain:** `finance` (expected `exchange`)
- **Cadre:** `unknown` (expected `exchange`)
- **Collections:** `['lois_finances_tn_2026', 'lois_finances_tn_2026', 'lois_finances_tn_2026', 'lois_finances_tn_2026', 'lois_finances_tn_2020']`
- **Before rerank:** `['2026-98', '2020-54']`
- **After rerank:** `['2026-98', '2023-72', '2026-55', '2024-65', '2020-54', '2025-12', '2021-13', '2021-15', '2025-23', '2025-18', '2024-14', '2024-20', '2024-13', '2024-64', '2021-23']`
- **Expected:** `['art_1', 'art_15']`
- **Recall@5:** 0.0000 · **MRR(CE):** 0.1250 · **Hit@5:** 0.0000 · **CE ΔMRR:** 0.1250
- **LLM context ids:** `['2026-98', '2023-72', '2026-55', '2024-65']`
- **Failure:** **Planner routing error** — expected_cadre != plan.cadre_key

### `is_corporate_tax` — FAIL

- **Question:** Quel est le régime de l'impôt sur les sociétés pour les entreprises ?
- **derived_search_query:** `Quel est le régime de l'impôt sur les sociétés pour les entreprises ?`
- **Domain:** `finance` (expected `finance`)
- **Cadre:** `unknown` (expected `business_fiscal`)
- **Collections:** `['lois_finances_tn_2020', 'lois_finances_tn_2020', 'lois_finances_tn_2020', 'lois_finances_tn_2020', 'lois_finances_tn_2020']`
- **Before rerank:** `['2020-39', '2020-37']`
- **After rerank:** `['2025-37', '2023-22', '2020-39', '2020-37', '2025-38', '2020-3', '2024-45', '2020-11', '2026-22', '2020-25', '2020-41', '2025-36', '2020-42', '2020-44', '2020-58']`
- **Expected:** `['2025-37', '2024-37']`
- **Recall@5:** 0.3333 · **MRR(CE):** 1.0000 · **Hit@5:** 1.0000 · **CE ΔMRR:** 0.5000
- **LLM context ids:** `['2025-37', '2023-22', '2020-39', '2020-37', '2025-38']`
- **Failure:** **Planner routing error** — expected_cadre != plan.cadre_key
