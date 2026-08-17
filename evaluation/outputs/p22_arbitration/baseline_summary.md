# Baseline Summary (live)

- Generated: `2026-08-07T15:10:46.106564+00:00`
- Samples: **8**
- Success: **4** / 8 (50.0%)

## Visual summaries

- Planner success   `██████████████████░░` 87.5%
- Hybrid Recall@5   `████░░░░░░░░░░░░░░░░` 0.2125
- CrossEncoder gain `███████████░░░░░░░░░` ΔMRR=0.1257

### Latency distribution (ms)

- `<10`: 0 `░░░░░░░░░░░░`
- `[10,50)`: 0 `░░░░░░░░░░░░`
- `[50,100)`: 0 `░░░░░░░░░░░░`
- `[100,500)`: 0 `░░░░░░░░░░░░`
- `[500,2000)`: 0 `░░░░░░░░░░░░`
- `[2000,10000)`: 0 `░░░░░░░░░░░░`
- `>=10000`: 8 `████████████`

### Failure distribution

- **Hybrid retrieval miss**: 2 `██████░░░░░░`
- **CrossEncoder ranking error**: 1 `███░░░░░░░░░`
- **Planner routing error**: 1 `███░░░░░░░░░`

## Aggregate metrics

### planner

| Metric | Value |
|---|---|
| `n` | 8 |
| `domain_match_rate` | 1.0000 |
| `cadre_match_rate` | 0.8750 |
| `avg_tag_coverage` | 0.8333 |
| `avg_derived_len` | 139.2500 |
| `avg_planner_latency_ms` | 385.7871 |
| `primary_preserved_rate` | 1.0000 |

### hybrid

| Metric | Value |
|---|---|
| `n` | 8 |
| `recall@1` | 0.0417 |
| `recall@3` | 0.2125 |
| `recall@5` | 0.2125 |
| `recall@10` | 0.2125 |
| `precision@5` | 0.1688 |
| `mrr` | 0.3750 |
| `hit_rate@5` | 0.6250 |
| `hit_rate@10` | 0.6250 |
| `top1_accuracy` | 0.1250 |
| `top3_accuracy` | 0.6250 |
| `avg_rrf_score` | 0.0298 |
| `avg_retrieval_score` | 0.0298 |
| `hybrid_latency_ms` | 60762.8008 |
| `n_retrieved` | 5.0000 |
| `collection_match_rate` | 1.0000 |

### rerank

| Metric | Value |
|---|---|
| `n` | 8 |
| `mrr_before` | 0.3750 |
| `mrr_after` | 0.5007 |
| `mrr_improvement` | 0.1257 |
| `top1_before` | 0.1250 |
| `top1_after` | 0.3750 |
| `top3_before` | 0.6250 |
| `top3_after` | 0.6250 |
| `avg_rerank_score` | 0.4108 |
| `after_recall@5` | 0.2542 |
| `after_precision@5` | 0.1500 |
| `hybrid_latency_ms` | 60762.8008 |

### llm

| Metric | Value |
|---|---|
| `n` | 8 |
| `expected_article_used_rate` | 0.6250 |
| `avg_context_coverage` | 0.2687 |
| `avg_lexical_coverage` | 0.3542 |
| `avg_answer_length` | 0.0000 |
| `hallucination_rate` | 0.0000 |
| `avg_citation_coverage` | n/a |
| `avg_llm_latency_ms` | 0.0000 |
| `answer_present_rate` | 0.0000 |

### latency

| Metric | Value |
|---|---|
| `avg_planner_ms` | 385.7871 |
| `avg_hybrid_ms` | 60762.8008 |
| `avg_total_ms` | 61151.2456 |
| `n` | 8 |

## Tables

### Top failing domains

- `finance`: 3
- `exchange`: 1

### Top failing legal themes

- `avantages fiscaux`: 2
- `pme`: 1
- `nouvellement créées`: 1
- `exonération`: 1
- `investisseur`: 1
- `export`: 1
- `totally exportatrice`: 1
- `compte en devises`: 1
- `code des changes`: 1

### Most frequent missing articles

- `2025-33`: 2
- `2024-33`: 2
- `2025-17`: 1
- `2017-389`: 1
- `2024-20`: 1
- `2025-20`: 1
- `art_15`: 1

### Most frequent wrongly retrieved articles

- `2021-19`: 2
- `2022-52`: 2
- `2020-29`: 2
- `2017-5`: 2
- `2026-22`: 1
- `2025-37`: 1
- `2024-31`: 1
- `2020-37`: 1
- `2026-46`: 1
- `2023-59`: 1
- `2023-34`: 1
- `2022-62`: 1
- `2026-83`: 1
- `2023-33`: 1
- `2024-23`: 1

**Average first relevant rank (after CE):** `5.2857`

## Per-question detail

### `pme_fiscal_advantages` — PASS

- **Question:** Quels sont les avantages fiscaux pour les PME ?
- **derived_search_query:** `Quels sont les avantages fiscaux pour les PME ? avantages fiscaux PME impôt sur les sociétés régime fiscal entreprise création d'entreprise avantages fiscaux loi de finances sociétés`
- **Domain:** `finance` (expected `finance`)
- **Cadre:** `business_fiscal` (expected `business_fiscal`)
- **Collections:** `['lois_finances_tn_2020', 'lois_finances_tn_2025', 'lois_finances_tn_2026', 'lois_finances_tn_2020', 'company_code']`
- **Before rerank:** `['2020-44', '2025-37', '2026-22', '2020-12', '2000-372']`
- **After rerank:** `['2025-37', '2021-19', '2022-52', '2020-29', '2026-22', '2020-44', '2024-31', '2020-39', '2020-26', '2020-3', '2000-372', '2024-48', '2026-63', '2023-48', '2024-29']`
- **Expected:** `['2025-33', '2025-37', '2024-33']`
- **Recall@5:** 0.2000 · **MRR(CE):** 1.0000 · **Hit@5:** 1.0000 · **CE ΔMRR:** 0.5000
- **LLM context ids:** `['2025-37', '2021-19', '2022-52', '2020-29', '2026-22', '2020-44', '2024-31', '2020-39', '2020-26']`

### `pme_newly_created` — FAIL

- **Question:** Quels sont les avantages fiscaux accordés aux PME nouvellement créées ?
- **derived_search_query:** `Quels sont les avantages fiscaux accordés aux PME nouvellement créées ? avantages fiscaux PME impôt sur les sociétés régime fiscal entreprise création d'entreprise avantages fiscaux loi de finances sociétés`
- **Domain:** `finance` (expected `finance`)
- **Cadre:** `business_fiscal` (expected `business_fiscal`)
- **Collections:** `['lois_finances_tn_2020', 'lois_finances_tn_2025', 'lois_finances_tn_2026', 'lois_finances_tn_2021', 'lois_finances_tn_2024']`
- **Before rerank:** `['2020-44', '2025-37', '2026-22', '2021-19', '2024-29']`
- **After rerank:** `['2025-37', '2021-19', '2020-29', '2024-31', '2020-37', '2026-22', '2023-37', '2020-44', '2022-52', '2020-26', '2020-3', '2024-48', '2026-38', '2024-29', '2023-58']`
- **Expected:** `['2025-33', '2024-33']`
- **Recall@5:** 0.0000 · **MRR(CE):** 0.0476 · **Hit@5:** 0.0000 · **CE ΔMRR:** 0.0476
- **LLM context ids:** `['2024-31', '2025-37', '2021-19', '2020-29', '2020-37', '2026-22', '2023-37', '2020-44', '2022-52']`
- **Failure:** **Hybrid retrieval miss** — no expected article in hybrid/CE/LLM pools

### `tva_taux_reduit` — PASS

- **Question:** Quel est le taux réduit de TVA applicable ?
- **derived_search_query:** `Quel est le taux réduit de TVA applicable ?`
- **Domain:** `finance` (expected `finance`)
- **Cadre:** `vat` (expected `vat`)
- **Collections:** `['lois_finances_tn_2022', 'lois_finances_tn_2023', 'lois_finances_tn_2026', 'lois_finances_tn_2026', 'lois_finances_tn_2022']`
- **Before rerank:** `['2022-63', '2023-24', '2026-46', '2026-47']`
- **After rerank:** `['2022-63', '2026-46', '2023-59', '2023-34', '2022-62', '2023-24', '2022-32', '2026-47', '2026-75', '2021-25', '2024-50', '2024-38', '2022-49', '2026-80', '2022-41']`
- **Expected:** `['2024-63', '2025-63']`
- **Recall@5:** 0.3333 · **MRR(CE):** 1.0000 · **Hit@5:** 1.0000 · **CE ΔMRR:** 0.0000
- **LLM context ids:** `[]`

### `investor_foreign_fiscal` — FAIL

- **Question:** Je suis un investisseur étranger, quels sont les avantages fiscaux ?
- **derived_search_query:** `Je suis un investisseur étranger, quels sont les avantages fiscaux ? loi de l'investissement avantages investissement primes d'investissement incitations fiscales investissement décret d'application investissement Tunisien résidant à l'étranger`
- **Domain:** `investment` (expected `finance`)
- **Cadre:** `investment` (expected `business_fiscal`)
- **Collections:** `['lois_finances_tn_2026', 'lois_finances_tn_2026', 'lois_finances_tn_2020', 'lois_finances_tn_2025', 'lois_finances_tn_2026']`
- **Before rerank:** `['2026-83', '2020-57', '2025-23', '2026-104']`
- **After rerank:** `['2026-83', '2017-5', '2023-33', '2024-23', '2017-8', '2016-19', '2023-48', '2017-18', '2022-22', '2023-70', '2017-3', '2017-21', '2026-82', '2024-1', '2018-1']`
- **Expected:** `['2025-17', '2025-18']`
- **Recall@5:** 0.0000 · **MRR(CE):** 0.1250 · **Hit@5:** 0.0000 · **CE ΔMRR:** 0.1250
- **LLM context ids:** `['2026-83', '2017-5', '2023-33', '2017-8', '2016-19', '2023-48', '2017-18']`
- **Failure:** **Planner routing error** — expected_cadre != plan.cadre_key

### `zdr_regional_prime` — PASS

- **Question:** Quelles sont les primes de développement régional pour un projet industriel ?
- **derived_search_query:** `Quelles sont les primes de développement régional pour un projet industriel ?`
- **Domain:** `investment` (expected `investment`)
- **Cadre:** `investment` (expected `investment`)
- **Collections:** `['lois_finances_tn_2024', 'investment_decrets', 'investment_law', 'investment_decrets', 'investment_decrets']`
- **Before rerank:** `['2024-47', '2017-3', '2016-19', '2017-5', '2024-1']`
- **After rerank:** `['2016-19', '2017-3', '2017-45', '2024-1', '2017-5', '2017-21', '2017-13', '2017-8', '2016-33', '2017-17', '2026-44', '2017-27', '2020-58', '2016-4', '2026-77']`
- **Expected:** `['art_3', '2017-389']`
- **Recall@5:** 0.3333 · **MRR(CE):** 0.5000 · **Hit@5:** 1.0000 · **CE ΔMRR:** 0.0000
- **LLM context ids:** `['2016-19', '2017-3', '2017-45', '2024-1', '2017-5', '2017-21', '2017-13', '2017-8', '2016-33', '2017-17']`

### `export_incentives` — FAIL

- **Question:** Quels avantages fiscaux pour une entreprise totalement exportatrice ?
- **derived_search_query:** `Quels avantages fiscaux pour une entreprise totalement exportatrice ? entreprise exportatrice avantages export`
- **Domain:** `investment` (expected `finance`)
- **Cadre:** `export` (expected ``)
- **Collections:** `['lois_finances_tn_2023', 'lois_finances_tn_2022', 'lois_finances_tn_2023', 'lois_finances_tn_2022', 'lois_finances_tn_2024']`
- **Before rerank:** `['2023-37', '2022-25', '2023-35', '2024-16']`
- **After rerank:** `['2022-25', '2023-37', '2023-35', '2023-49', '2022-52', '2025-37', '2023-69', '2026-74', '2023-48', '2023-33', '2024-37', '2021-15', '2026-83', '2017-7', '2023-47']`
- **Expected:** `['2025-20', '2024-20']`
- **Recall@5:** 0.0000 · **MRR(CE):** 0.0000 · **Hit@5:** 0.0000 · **CE ΔMRR:** 0.0000
- **LLM context ids:** `['2024-16']`
- **Failure:** **Hybrid retrieval miss** — no expected article in hybrid/CE/LLM pools

### `exchange_compte_devises` — FAIL

- **Question:** Puis-je ouvrir un compte en devises en Tunisie ?
- **derived_search_query:** `Puis-je ouvrir un compte en devises en Tunisie ? code des changes transfert de devises rapatriement de fonds autorisation de change Tunisien résidant à l'étranger opérations de change`
- **Domain:** `exchange` (expected `exchange`)
- **Cadre:** `exchange` (expected `exchange`)
- **Collections:** `['exchange_circular', 'exchange_circular', 'exchange_circular', 'exchange_circular', 'exchange_decree']`
- **Before rerank:** `['2019-4', '2019-1', '2019-2', '2016-3', '1977-25']`
- **After rerank:** `['1977-25', '2016-3', '2019-1', '2019-2', '2019-4', '1977-26', '2016-5']`
- **Expected:** `['art_1', 'art_15']`
- **Recall@5:** 0.5000 · **MRR(CE):** 0.3333 · **Hit@5:** 1.0000 · **CE ΔMRR:** -0.1667
- **LLM context ids:** `['1977-25', '2016-3', '2019-1']`
- **Failure:** **CrossEncoder ranking error** — first-hit rank 2→3, mrr 0.500→0.333

### `is_corporate_tax` — PASS

- **Question:** Quel est le régime de l'impôt sur les sociétés pour les entreprises ?
- **derived_search_query:** `Quel est le régime de l'impôt sur les sociétés pour les entreprises ?`
- **Domain:** `finance` (expected `finance`)
- **Cadre:** `business_fiscal` (expected `business_fiscal`)
- **Collections:** `['lois_finances_tn_2020', 'lois_finances_tn_2020', 'lois_finances_tn_2020', 'lois_finances_tn_2020', 'lois_finances_tn_2020']`
- **Before rerank:** `['2020-39', '2020-37']`
- **After rerank:** `['2025-37', '2023-22', '2020-39', '2020-37', '2025-38', '2020-3', '2024-45', '2020-11', '2026-22', '2020-25', '2020-41', '2025-36', '2020-42', '2020-44', '2020-58']`
- **Expected:** `['2025-37', '2024-37']`
- **Recall@5:** 0.3333 · **MRR(CE):** 1.0000 · **Hit@5:** 1.0000 · **CE ΔMRR:** 0.5000
- **LLM context ids:** `['2025-37', '2023-22', '2020-39', '2020-37', '2025-38']`
