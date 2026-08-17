# Retrieval Evaluation Report (P17)

- Generated: `2026-08-06T19:52:12.550420+00:00`
- Mode: `offline`
- Samples: `8`
- Dataset: `C:\Users\Mega-PC\Desktop\ajout_de_la_loi de_finance\evaluation\datasets\benchmark_questions.json`

## PLANNER

| Metric | Value |
|---|---|
| `n` | 8 |
| `domain_match_rate` | 1.0000 |
| `cadre_match_rate` | 1.0000 |
| `avg_tag_coverage` | 1.0000 |
| `avg_derived_len` | 93.6250 |
| `avg_planner_latency_ms` | 1.0000 |
| `primary_preserved_rate` | 1.0000 |

## HYBRID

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

## RERANK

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

## LLM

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

## LATENCY

| Metric | Value |
|---|---|
| `avg_planner_ms` | 1.0000 |
| `avg_hybrid_ms` | 2.0000 |
| `avg_total_ms` | 3.5000 |
| `n` | 8 |

## Per-sample summary

| id | hybrid recall@5 | CE mrr_after | LLM ctx coverage | error |
|---|---:|---:|---:|---|
| pme_fiscal_advantages | 0.6000 | 1.0000 | 0.8000 |  |
| pme_newly_created | 0.6667 | 1.0000 | 1.0000 |  |
| tva_taux_reduit | 0.6667 | 1.0000 | 1.0000 |  |
| investor_foreign_fiscal | 0.5000 | 1.0000 | 1.0000 |  |
| zdr_regional_prime | 0.6667 | 1.0000 | 1.0000 |  |
| export_incentives | 0.6667 | 1.0000 | 1.0000 |  |
| exchange_compte_devises | 1.0000 | 1.0000 | 1.0000 |  |
| is_corporate_tax | 0.6667 | 1.0000 | 1.0000 |  |
