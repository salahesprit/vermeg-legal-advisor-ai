# Audit synthèse — « Les projets industriels bénéficient-ils d'aides ? »

**Date :** 2026-07-28  
**Périmètre :** couche renderer / synthèse uniquement (retrieval et reranker gelés, CHUNK_ONLY validé)

---

## 1. Chaîne post-reranker (tracée)

```
run_legal_retrieval (CHUNK_ONLY)
  └─ hybrid_search → business filters → reranker → adjustments
  └─ prepare_articles_for_llm
       └─ select_chunks_for_llm (seuil 0.07, max 10)
       └─ merge_article_chunks
  └─ coherence_orchestrator → _run_finance_pipeline
       └─ run_finance_agent
            ├─ extract_legal_facts → LegalFacts
            ├─ build_rich_extraction_report → fiscal / financial / customs
            └─ has_exploitable_content  ⚠️ GARDE-FOU
       └─ si has_exploitable_content == False
            → INSUFFICIENT_FINANCE_DATA_RESPONSE (fallback dur)
       └─ sinon prepare_finance_answer
            └─ is_investment_finance_question → build_investment_finance_structured_answer
                 └─ extract_investment_finance_content
                 └─ _apply_advantage_hints sur combined_text
            └─ si intro « sans détailler suffisamment les avantages »
                 → fallthrough build_general_finance_structured_answer
```

**Note :** `group_by_article()` n'intervient pas sur le pipeline finance standard ; la déduplication est faite par `merge_article_chunks` / `select_chunks_for_llm`.

---

## 2. Articles reçus par le renderer (CHUNK_ONLY vs FULL)

| Rang | FULL | CHUNK_ONLY |
|------|------|------------|
| 1 | Art. 2 (DEC2017) | Art. 2 (DEC2017) |
| 2 | Art. 27 | Art. 45 |
| 3 | Art. 21 | Art. 27 |
| 4 | Art. 45 | **Art. 3** |
| 5 | Art. 9 | Art. 30 |
| 6 | Art. 2 (DEC2024) | Art. 1 (DEC2024) |
| 7 | Art. 30 | Art. 2 (DEC2024) |
| 8 | Art. 3 | Art. 9 |
| 9 | Art. 1 (DEC2024) | Art. 21 |
| 10 | **Art. 13** | **Art. 4 (loi 2016-71)** |

- **Overlap :** 9/10 articles identiques (collections `investment_decrets` + loi investissement).
- **Seul swap :** `DEC2017_2017_389_ART13` → `investment_2016-71_Art. 4`.
- **Ordre :** modifié (Art. 3 plus haut en CHUNK_ONLY).

Scripts : `scripts/audit_synthesis_industrial.py`, `scripts/audit_synthesis_industrial.json`

---

## 3. Extraction `extract_investment_finance_content()`

### Constats

1. **Les avantages ne viennent pas du filtre phrase-à-phrase en mode FULL**  
   Sur FULL, `matched: 0` pour tous les articles au niveau sentence — les 3 `financial_advantages` proviennent de **`_apply_advantage_hints(combined_text)`** (regex sur le corpus concaténé).

2. **CHUNK_ONLY extrait en plus des phrases depuis Art. 3 et Art. 1**  
   Grâce au réordonnancement, Art. 3 (rank 4) matche 10 phrases « prime / incitation ».

3. **Phrases rejetées à tort potentiel**  
   Art. 27 contient *« prime de recherche et développement »* (ministère de l'industrie) mais est filtré par `_sentence_matches_question` (`q_wants_primes` exige `_AID_RE` sur la phrase, sans accepter `investissement + mot-clé profil`).

4. **`prepare_finance_answer` fonctionne dans les deux cas**  
   Appel direct → réponse correcte *« primes, aides ou incitations pour projet industriel »* pour FULL **et** CHUNK_ONLY.

### Conclusion extraction

**La synthèse sait construire la réponse.** Le fallback observé en régression orchestrateur **ne vient pas** de `extract_investment_finance_content()` ni du fallthrough `build_general_finance`.

---

## 4. Cause racine identifiée

### Fichier : `investment_engine/agents/finance_agent.py` (L138-139)

```python
has_exploitable_content = (
    has_exploitable_legal_facts(legal_facts)
    or bool(rich_extraction.get("fiscal_advantages"))
)
```

| Mode | `legal_facts` exploitable | `fiscal_advantages` | `financial_advantages` (rich) | `has_exploitable_content` | Orchestrateur |
|------|---------------------------|---------------------|-------------------------------|---------------------------|---------------|
| FULL | **True** (1 procédure Art. 13) | [] | 3 primes | **True** | `prepare_finance_answer` → OK |
| CHUNK_ONLY | **False** | [] | 3 primes (identiques) | **False** | `INSUFFICIENT_FINANCE_DATA_RESPONSE` → fallback |

Script de preuve : `scripts/trace_finance_agent_gate.py`

**Mécanisme :**

- FULL conserve Art. 13 → `extract_legal_facts` extrait une procédure (*« Obligation de présenter les justificatifs… »*) → `has_exploitable_legal_facts` = True → pipeline continue.
- CHUNK_ONLY remplace Art. 13 par Art. 4 → `LegalFacts` vide → seul `fiscal_advantages` est testé dans le garde-fou → **ignore les `financial_advantages` déjà extraits** → blocage avant `prepare_finance_answer`.

C'est une **régression de garde-fou**, pas de retrieval ni de reranker :

- dépendance fragile à **un seul article** (Art. 13) pour franchir le gate ;
- **logique booléenne incomplète** (financial/customs ignorés).

---

## 5. Correctif minimal proposé

**Fichier :** `investment_engine/agents/finance_agent.py`  
**Changement :** considérer tout avantage riche comme exploitable :

```python
from investment_engine.investment_finance_synthesis import _has_any_advantage

has_exploitable_content=(
    has_exploitable_legal_facts(legal_facts)
    or _has_any_advantage(rich_extraction)
),
```

- **Scope :** 1 fichier, ~3 lignes.
- **Ne touche pas :** retrieval, reranker, chunking, BGE.
- **Effet :** si `build_rich_extraction_report` a trouvé des primes/aides (comme pour les projets industriels), l'orchestrateur appelle `prepare_finance_answer` au lieu du fallback.

---

## 6. Tests reproductibles proposés

1. **Unitaire (mock)** — `test_finance_agent.py` : `financial_advantages` non vide + `LegalFacts` vide → `has_exploitable_content is True`.
2. **Synthèse** — `test_synthesis_industrial_regression.py` : `prepare_finance_answer` sur fixture CHUNK_ONLY-like → pas de *« ne contiennent pas d'information »*.
3. **Non-régression PME** — fixture articles PME → pas de fallback (inchangé).

---

## 7. Artefacts

| Fichier | Rôle |
|---------|------|
| `scripts/audit_synthesis_industrial.py` | Audit extraction + renderer |
| `scripts/trace_finance_agent_gate.py` | Preuve garde-fou |
| `scripts/trace_legal_facts_diff.py` | Diff LegalFacts Art. 13 |
| `docs/tickets/TICKET-regression-projets-industriels.md` | Ticket suivi |
