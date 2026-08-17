# Audit — Moteur de pertinence juridique

**Date :** 28 juillet 2026  
**Périmètre :** `fact_fusion.py`, `harmonize.py`, `base.py` uniquement.

---

## 1. Problème

Le renderer produit une consultation structurée, mais la **sélection des faits** laissait passer des libellés génériques (« Mesures fiscales », « Incitations diverses ») qui n'apportent aucune réponse juridique exploitable.

Objectif : **peu de faits, mais uniquement les bons** — niveau cabinet d'avocats spécialisé.

---

## 2. Causes racines

| Problème | Cause |
|----------|--------|
| Avantages génériques affichés | `is_presentable_fact` basé sur `question_match` + `score` sans analyse sémantique |
| Pas de distinction précision | Aucune notion de spécificité juridique (HIGH vs LOW) |
| Doublons sémantiques | Fusion limitée aux alias de `fact_dedupe.py` (hors périmètre) |
| Articles vides ou peu utiles | `ArticleBlock.has_content` sans filtre qualité |
| Dump de faits | Pas de synthèse métier structurée (quels avantages / pourquoi / conditions / limites) |

---

## 3. Architecture implémentée

### 3.1 GenericFact (`is_generic_fact`)

Détecte les libellés sans objet juridique précis :

- « mesures », « dispositions », « incitations », « avantages », « fiscalité », « régime »
- sans complément normatif (prime nommée, exonération IS/TVA, domiciliation, etc.)

**Action :** score = 0, exclusion systématique.

### 3.2 LegalSpecificity

| Niveau | Exemples |
|--------|----------|
| **HIGH** | Prime de développement régional, Prime d'infrastructure, Exonération IS/TVA |
| **MEDIUM** | Conditions, obligations, limites nommées |
| **LOW** | Mesures fiscales, Incitations diverses |

### 3.3 legal_relevance_score

Score composite (0–1) :

| Facteur | Poids |
|---------|-------|
| question_match | 15 % |
| question_score | 20 % |
| importance | 15 % |
| score | 15 % |
| rerank (articles index) | 10 % |
| specificity | 15 % |
| legal_precision | 5 % |
| nombre de sources | 5 % |

**Seuil :** `MIN_LEGAL_RELEVANCE_SCORE = 0.42` pour avantages ; `0.35` pour conditions/obligations.

### 3.4 Fusion avantages similaires (`merge_similar_advantages`)

Canonisation locale (sans modifier `fact_dedupe.py`) :

- Prime régionale / Prime ZDR → **Prime de développement régional**
- Sources agrégées sur le libellé préféré

### 3.5 Filtrage articles (`filter_article_blocks`)

Un article n'est conservé que s'il contient au moins un fait au-dessus du seuil de pertinence.

### 3.6 BusinessSynthesis

Structure répondant aux 4 questions métier :

1. **Quels avantages ?** — `advantages_summary` + `key_advantages`
2. **Pourquoi ?** — `why_summary` (traits projet, TVA, IS…)
3. **Sous quelles conditions ?** — `conditions_summary`
4. **Quelles limites ?** — `limits_summary`

Injectée dans `executive_summary` via `harmonize.py`.

---

## 4. Fichiers modifiés

### `base.py`
- `LegalFactEntry.legal_relevance_score`, `legal_specificity`
- `LegalSpecificity`, `BusinessSynthesis`
- `KnowledgeGraph.business_synthesis`

### `fact_fusion.py`
- Moteur GenericFact / LegalSpecificity / legal_relevance_score
- `merge_similar_advantages`, `filter_article_blocks`, `build_business_synthesis`
- `is_presentable_fact` et `finalize_knowledge_for_render` branchés sur le filtrage qualité

### `harmonize.py`
- Construction de `business_synthesis`
- `executive_summary` enrichi par la synthèse métier

---

## 5. Tests (`test_legal_relevance.py`)

| Cas | Vérification |
|-----|--------------|
| Génériques | Mesures fiscales, incitations diverses → filtrés |
| Spécifiques | Primes nommées, exonérations IS/TVA → conservés |
| Fusion | Prime ZDR + Prime régionale → une entrée fusionnée |
| Cumul exportatrice + ZDR | Pas de génériques, synthèse métier présente |
| TVA | Exonération TVA conservée, why_summary mentionne TVA |
| IS | Exonération IS HIGH specificity |
| ZDR | Prime ZDR canonisée, mesures diverses exclues |
| Change | Domiciliation conservée, dispositions générales exclues |

---

## 6. Résultat attendu

- Réponses avec **3–5 avantages nommés** au lieu de listes exhaustives
- Zéro libellé générique dans la synthèse
- Articles juridiques uniquement lorsqu'ils justifient la réponse
- Synthèse métier orientée client, pas inventaire documentaire

---

## 7. Limites connues

- La fusion sémantique reste heuristique (alias + tokens) ; pas d'embedding sur les libellés
- Le rerank score dépend des métadonnées articles transmises par la fusion amont (non modifiée)
- Les obligations de change conservent un seuil plus bas (0.35) pour ne pas les perdre sur questions dédiées
