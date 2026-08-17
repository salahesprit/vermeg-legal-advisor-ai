# Audit — Legal Reasoning Engine (Phase 6)

**Date :** 28 juillet 2026  
**Périmètre :** `fact_fusion.py`, `harmonize.py`, `render.py`, `base.py`

---

## 1. Objectif

Passer d'une présentation de faits à une **consultation juridique argumentée** : le moteur explique pourquoi un avantage s'applique, pourquoi un autre est écarté, pourquoi le cumul est envisageable, quels risques subsistent, et sur quels textes repose la conclusion.

---

## 2. Structures créées (`base.py`)

| Structure | Rôle |
|-----------|------|
| `LegalEvidence` | Citation + conclusion supportée |
| `AdvantageApplicability` | Avantage retenu + motifs d'applicabilité + preuves |
| `ExclusionReasoning` | Avantage écarté + motifs de rejet |
| `CumulAnalysis` | Analyse argumentée du cumul (pas un simple « oui ») |
| `LegalRisk` | Risque identifié (cessation, change, administration) |
| `ConflictReasoning` | Conflit Texte A / Texte B + nature + recommandation |
| `LegalOpinion` | Avis / Analyse / Fondement / Risques / Conclusion |
| `LegalReasoning` | Objet racine : issue, texts, analysis, conditions, limitations, confidence |

---

## 3. Moteur (`fact_fusion.py`)

### Applicabilité
`build_advantage_applicability()` — relie chaque avantage retenu à :
- traits projet (exportatrice, ZDR)
- sources identifiées (loi 2016-71, décret 2017-389, LF 2025/2026)
- conditions retrouvées

### Cumul
`build_cumul_analysis()` produit :
> Le cumul est juridiquement envisageable car :
> - les avantages proviennent de textes différents ;
> - aucun texte identifié ne prévoit une exclusion expresse ;
> - les conditions restent indépendantes.

### Exclusions
`explain_exclusion()` + `collect_excluded_advantages()` — compare snapshot pré/post filtrage qualité.

### Risques
`build_legal_risks()` — cessation, obligations de change, contrôle administration.

### Conflits
`build_conflict_reasonings()` — alerte « Un conflit potentiel a été identifié » + recommandation.

### Orchestration
`build_legal_reasoning()` assemble le tout et génère `LegalOpinion`.

---

## 4. Harmonisation (`harmonize.py`)

- Snapshot `pre_views` / `raw_transversal` avant `finalize_knowledge_for_render`
- Appel `build_legal_reasoning()` après construction du graphe
- Stockage dans `KnowledgeGraph.legal_reasoning`

---

## 5. Rendu (`render.py`)

Nouvelle section **Avis juridique** :
1. **Avis** — synthèse en ton juridique (« Au regard des textes consultés… »)
2. **Analyse** — cumul + applicabilité par avantage
3. **Éléments écartés** — exclusions justifiées
4. **Fondement** — liste des textes (LegalEvidence)
5. **Risques**

Enrichissements :
- `_render_pourquoi()` utilise `legal_reasoning.analysis`
- `_render_advantage_applicability()` sous Avantages principaux
- Conflits via `ConflictReasoning` structuré

---

## 6. Ton juridique

Formulations imposées par construction :
- « Au regard des textes consultés… »
- « L'analyse des dispositions applicables… »
- « Aucun texte identifié ne prévoit… »

Jamais : « Le système pense que… »

---

## 7. Tests (`test_legal_reasoning.py`)

| Cas | Vérification |
|-----|--------------|
| Applicabilité exportatrice + ZDR | motifs + evidence |
| Cumul argumenté | pas « cumul possible » seul |
| Exclusion générique | raisons explicites |
| Structure LegalReasoning | issue, texts, opinion |
| Render | sections Avis / Analyse / Fondement / Risques |
| Conflit | alerte + nature |
| Risque | cessation identifiée |

---

## 8. Résultat

Le moteur produit une **consultation argumentée** :
- pourquoi chaque avantage retenu s'applique
- pourquoi les autres sont écartés
- pourquoi le cumul est envisageable
- quels risques et conflits subsistent
- sur quels textes repose l'avis

Les couches retrieval / reranker / router restent inchangées.
