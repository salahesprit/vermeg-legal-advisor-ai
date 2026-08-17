# Audit final — Renderer consultation juridique

**Date :** 28 juillet 2026  
**Périmètre :** `render.py`, `harmonize.py`, `fact_fusion.py`, `base.py` uniquement.

---

## 1. Contexte

Le moteur RAG répondait correctement sur le fond mais produisait un rendu de type **dump de données** : blocs article vides, obligations de change dans le cœur de la réponse, conditions dupliquées, bibliographie répétée.

Les couches retrieval, reranker, embeddings, router et agents sont **inchangées**.

---

## 2. Causes racines identifiées

| # | Symptôme | Cause racine |
|---|----------|--------------|
| 1 | Bloc `Décret 2017-389` avec seulement « Sources » | `_render_article_block` affichait l'en-tête + sources même sans avantages ; blocs conditions-only passaient dans la section avantages |
| 2 | Obligations de change dans le corps | `_collect_global_entries("obligations")` mélangeait tout sans filtre `question_score` ni contexte cumul |
| 3 | Doublon Conditions / Conditions du cumul | `cumul_conditions.description` + `_render_global_conditions` + eligibility redondants |
| 4 | Ton rapport (Oui → liste • Prime…) | Structure production 8 sections orientée faits, pas consultation |
| 5 | Tiers `Très pertinents` / `Pertinents` | Labels internes non alignés sur PRINCIPAL / SECONDARY / COMPLEMENTARY |
| 6 | Sources répétées | `append_sources_to_answer` + sources inline + blocs article |
| 7 | Tri article incomplet | Tri sur `primary_source` uniquement, pas sur `article_ref` |
| 8 | Graphe recopié | Renderer exposait le KG tel quel au lieu de synthétiser |

---

## 3. Modifications implémentées

### `base.py`
- `ArticleBlock.has_advantages`, `is_substantive`
- `AdvantageTier.stars`
- `KnowledgeGraph.unified_conditions`, `ancillary_obligations`

### `fact_fusion.py`
- Tiers : `principal` / `secondary` / `complementary` → PRINCIPAL ⭐⭐⭐, SECONDARY ⭐⭐, COMPLEMENTARY ⭐
- `sort_article_blocks()` — hiérarchie Loi > Code > Décret > Arrêté > Circulaire
- `collect_unified_conditions()` — fusion cumul + éligibilité + conditions avantages
- `split_obligations_by_relevance()` / `is_ancillary_obligation()` — change hors cœur sur questions cumul
- `build_short_answer()` — paragraphe narratif exportatrice + ZDR
- `build_consultation_conclusion()` — synthèse métier

### `harmonize.py`
- Branchement sur les builders ci-dessus avant construction du `KnowledgeGraph`

### `render.py`
Nouvelle structure :

1. **Réponse** — narrative + confiance
2. **Pourquoi ?** — domaines + articulation change/cumul
3. **Avantages principaux** — tiers avec étoiles, sans blocs vides
4. **Conditions** — liste unifiée unique
5. **Limites**
6. **Autres obligations** — change et faible pertinence
7. **Fondement juridique** — preuves par article, sans bibliographie dupliquée
8. **Conclusion** — synthèse

Supprimé du corps principal :
- Section « Conditions du cumul »
- `append_sources_to_answer` en fin de réponse
- Affichage article + Sources sans avantages

---

## 4. Tests ajoutés

Fichier `test_render_consultation.py` :
- Sections consultation présentes
- Pas de bloc vide avec Sources dans avantages
- Obligations exchange en « Autres obligations »
- Conditions unifiées sans doublon ZDR
- Tiers PRINCIPAL + étoiles
- Réponse narrative cumul exportatrice

Tests existants mis à jour : `test_knowledge_graph_production.py`.

---

## 5. Résultat attendu

Le moteur produit une **consultation juridique** :
- concise et argumentée
- hiérarchisée (tiers + fondement juridique)
- sans doublons ni blocs vides
- où les textes servent de **preuves**, pas de substitut à la réponse

---

## 6. Limites connues

- La qualité rédactionnelle dépend toujours des faits extraits par les agents (non modifiés).
- Les conflits de prime restent signalés en section dédiée si détectés.
- Le fondement juridique liste les libellés de faits ; un rédacteur SLM pourra enrichir la prose ultérieurement sans toucher au retrieval.
