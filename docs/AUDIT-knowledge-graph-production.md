# Audit — Knowledge Graph production

Date : 2026-07-28  
Périmètre : KG, harmonize, fact_fusion, render, merge, base uniquement.  
Gelé : retrieval, reranker, BM25, hybrid search, RRF, embeddings, chunking.

---

## Avant

| Limite | Impact |
|--------|--------|
| Faits listés à plat, sans regroupement par article | Structure peu juridique |
| Sources traitées à égalité | Libellés issus de décrets vs lois |
| Pas de score de confiance global | Ton uniforme quelle que soit la couverture |
| Cumul : texte libre dans cross_links | Pas de rubrique dédiée |
| Conflits : chaînes textuelles | Pas de Texte A / Texte B structuré |
| Avantages non hiérarchisés | Tout au même niveau |
| Renderer multi-sections redondant | Listes dupliquées domaine + global |

---

## Causes racines

1. `KnowledgeGraph` ne portait pas de blocs article ni de métadonnées de confiance.
2. `fact_dedupe` fusionnait par libellé sémantique, pas par référence d'article.
3. `harmonize` produisait des vues domaine plates sans couche de présentation.
4. `render_knowledge_graph` empilait domain_views + merged + obligations sans orchestration.

---

## Correctifs (minimal)

| Fichier | Ajout |
|---------|-------|
| `base.py` | `ArticleBlock`, `AdvantageTier`, `CumulCondition`, `LegalConflictDetail`, `LegalConfidence` |
| `fact_fusion.py` | Fusion par article, priorité sources, tiers, confiance, cumul, conflits |
| `harmonize.py` | Branchement des enrichissements KG |
| `render.py` | Structure 8 sections production |

---

## Après — comportement

### Fusion par article

```
Décret n°2017-389 — art. 7
  Avantages
    • Prime ZDR
    • Prime infrastructure
  Sources
    • Décret n°2017-389 — art. 7
```

### Priorité sources

Loi > Code > Décret > Arrêté > Circulaire > Guide — toutes les références conservées.

### Confiance juridique

`Très élevé` / `Élevé` / `Moyen` / `Faible` — facteurs : rerank, sources, domaines, fusion, conflits.

### Renderer

1. Réponse courte  
2. Pourquoi  
3. Avantages applicables  
4. Conditions  
5. Limites  
6. Obligations  
7. Sources juridiques  
8. Conclusion  

---

## Tests

```bash
python -m unittest test_knowledge_graph_production.py test_knowledge_fusion.py test_fact_dedupe.py -v
```
