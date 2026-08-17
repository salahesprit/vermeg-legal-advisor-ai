# Audit — couche fusion des connaissances

Date : 2026-07-28  
Périmètre : harmonisation, fusion, renderer, knowledge graph uniquement.  
Exclus : retrieval, reranker, BM25, hybrid search, RRF, embeddings, chunking.

---

## 1. Symptômes observés (avant)

| Problème | Exemple | Impact |
|----------|---------|--------|
| Doublons d'avantages | Deux objets « Prime de développement régional » | Redondance dans le rendu |
| Mélange de domaines | Prime d'investissement dans la vue Finance | Confusion corpus juridique |
| Faits peu pertinents en synthèse | question_match=false ou score < 0.35 | Sur-promesse |
| Recommandations non fondées | Documenter le bénéfice sans preuve | Risque juridique |
| Conditions dupliquées | advantages + conditions + eligibility | Lisibilité dégradée |

---

## 2. Causes racines

### Doublons

- harmonize._domain_advantages re-parse les bullets agent deja fusionnes
- fact_dedupe sans alias pour prime de developpement regional
- Comparaison sur text brut au lieu du libelle canonique

### Melange de domaines

- Pas de garde semantique post-extraction par corpus
- fact_merge.merge_cross_domain_advantages sans filtre contenu

### Pertinence et recommandations

- skip_question_filter=True dans les vues domaine
- transversal sans filtre question_match / score
- _build_recommendations generait Documenter le benefice sans source

### Conditions

- Conditions attachees aux avantages ET listees dans conditions/eligibility

---

## 3. Correctifs appliques

| Fichier | Changement |
|---------|------------|
| fact_fusion.py (nouveau) | fact_belongs_to_domain, is_presentable_fact, unify_domain_conditions |
| fact_dedupe.py | Alias prime_developpement_regional |
| fact_merge.py | Filtre domaine avant fusion |
| harmonize.py | Dedup, garde domaine, transversal filtre, recommandations conservatrices |
| render.py | merged_advantages avec filter_presentable_facts |

Architecture conservee : Question -> Intent -> Router -> Agents -> KG -> Fusion -> Renderer

---

## 4. Comportement attendu (apres)

- Un objet Prime de developpement regional avec sources Loi 2016-71 + Decret 2017-389
- Finance : fiscal/TVA/IS/douane uniquement ; Investment : primes/subventions ; Exchange : change
- Faits score < 0.35 exclus de recommendations, executive_summary, merged_advantages, conclusion
- Recommandations avec preuve juridique explicite uniquement

---

## 5. Tests

```bash
python -m unittest test_knowledge_fusion.py test_fact_dedupe.py -v
```
