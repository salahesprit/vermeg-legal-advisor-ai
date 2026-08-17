# P17 — Retrieval Evaluation Framework

Read-only evaluation of the production retrieval pipeline.  
**Does not modify** planner, Hybrid, CrossEncoder, scores, thresholds, or prompts.

## Layout

```
evaluation/
├── datasets/benchmark_questions.json
├── runner.py              # CLI entry
├── metrics.py             # Recall@K, Precision@K, MRR, Hit Rate, …
├── ids.py                 # article id normalization (YYYY-NN / art_NN)
├── dataset.py             # load / validate benchmark
├── pipeline_probe.py      # timed calls to production APIs (or offline stubs)
├── planner_eval.py
├── retrieval_eval.py      # Hybrid
├── rerank_eval.py         # CrossEncoder ranking
├── llm_eval.py            # deterministic context / citation checks (no GPT)
├── report.py              # JSON / Markdown / CSV
├── html_report.py         # optional HTML dashboard
└── README.md
```

## Production path under test (untouched)

```
V0 question
 → RetrievalPlanner → V2 derived_search_query
 → Hybrid (Dense + BM25 + RRF)
 → RetrievalContext / CE query
 → CrossEncoder
 → prepare_articles_for_llm
 → (optional) LLM
```

Live probes call:

- `investment_engine.control_plane.prepare_control_plane`
- `investment_engine.agents.retrieval.run_legal_retrieval`

and read existing `intent["_debug"]` fields (`top5_before_rerank`, `_all_reranked`).

## Benchmark format

```json
{
  "id": "pme_fiscal_advantages",
  "question": "Quels sont les avantages fiscaux pour les PME ?",
  "expected_articles": ["2025-33", "2025-37"],
  "expected_collection": "lois_finances_tn",
  "expected_domain": "finance",
  "expected_cadre": "business_fiscal",
  "expected_tags": ["pme", "exonération"],
  "guidance_answers": {},
  "notes": "…"
}
```

Add as many rows as needed (designed for hundreds).

Article ids accept `YYYY-NN`, `art_NN`, or free text containing article numbers.

## Metrics

| Stage | Metrics |
|---|---|
| Planner | domain/cadre match, tag coverage in derived query, derived length, planner latency |
| Hybrid | Recall@{1,3,5,10}, Precision@5, MRR, Hit Rate, avg RRF, collection match, hybrid latency |
| CrossEncoder | MRR before/after, MRR Δ, Top1/Top3, first-hit rank Δ, avg rerank score |
| LLM (deterministic) | expected article in context, context/lexical coverage, citation coverage, hallucination flag, answer length |
| Latency | planner / hybrid / total |

## How to run

From repo root:

```bash
# Smoke test (no Qdrant / models)
python -m evaluation --offline --out evaluation/outputs/offline

# Live evaluation against production stack
python -m evaluation --out evaluation/outputs/live

# Subset
python -m evaluation --offline --ids pme_fiscal_advantages tva_taux_reduit --limit 5
```

Outputs (under `--out`):

- `evaluation_report.json`
- `evaluation_report.md`
- `evaluation_report.html`
- `per_sample.csv`
- `planner_per_sample.csv`
- `hybrid_per_sample.csv`
- `rerank_per_sample.csv`
- `llm_per_sample.csv`

## Notes

- `--offline` uses synthetic probes to validate the framework itself.
- LLM metrics do **not** call GPT; they score prepared context (and optional answer text if present).
- Gold article lists in the seed dataset are illustrative starting points — refine against your corpus before trusting live scores.
