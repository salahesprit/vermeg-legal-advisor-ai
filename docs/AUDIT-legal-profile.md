# Audit — Legal User Profiling

**Date :** 29 juillet 2026  
**Périmètre :** `investment_engine/legal_profile.py`, intégration `harmonize.py` / `render.py` / `base.py`  
**Hors périmètre (inchangé) :** retrieval, embeddings, reranker, BM25, RRF, chunking, indexation, hybrid search, agents métiers

---

## 1. Problème

Pour des questions comme *« Je suis TRE, quels sont mes avantages fiscaux ? »*, le moteur produisait une réponse juridiquement correcte mais **trop générale**, faute de connaître l'objectif réel (investir, importer, transférer des devises, etc.).

---

## 2. Solution : Legal User Profiling

Couche **avant la fusion finale** (`harmonize_knowledge`) qui :

1. Détecte si la question est suffisamment précise
2. Sinon, identifie le type de profil à compléter
3. Pose des questions structurées (choix multiples)
4. Bloque la réponse générique et affiche une demande de clarification
5. Enrichit la question une fois le profil complété

---

## 3. Module `legal_profile.py`

| Fonction | Rôle |
|----------|------|
| `needs_profile(question)` | True si informations indispensables manquantes |
| `profile_type(question)` | `tre`, `fiscal_advantages`, `investment`, `exoneration`, `sufficient` |
| `required_questions(profile_type, …)` | Prochaine question selon l'arbre de décision |
| `profile_complete(profile)` | Profil suffisant pour réponse ciblée |
| `missing_fields(profile)` | Liste des champs encore requis |
| `build_legal_profile(question, answers)` | Construit `LegalProfile` |
| `is_question_sufficiently_precise(question)` | Pas de profiling (ex. cumul exportatrice + ZDR) |
| `enrich_question_with_profile(…)` | Fusionne réponses dans la question pour harmonize |

---

## 4. Structure `LegalProfile` (`base.py`)

| Champ | Description |
|-------|-------------|
| `status` | `complete` \| `incomplete` |
| `profile_type` | Type de parcours |
| `issue` | Question initiale |
| `missing_information` | IDs des champs manquants |
| `questions` | Questions à afficher |
| `answers` | Réponses utilisateur |
| `confidence` | Confiance dans le profil |

---

## 5. Arbres de décision

### TRE (priorités : objectif → activité → localisation → forme juridique)

```
TRE
 ↓
Objectif ? (investir, créer société, importer véhicule, …)
 ↓ si investir
Type d'investissement ? → Localisation ? → Activité ? → Forme juridique ?
```

### Avantages fiscaux génériques

→ Secteur ? (Agriculture, Industrie, Services, …)

### Investissement vague

→ Type → Localisation → Activité

### Exonérations

→ Personne physique / Société → Résident / TRE / Non résident

---

## 6. Questions suffisamment précises (pas de profiling)

Exemples :
- Entreprise totalement exportatrice + ZDR + cumul lois de finances
- Question avec article, régime et localisation explicites

---

## 7. Intégration pipeline

```
Question
  ↓
build_legal_profile()     ← AVANT fusion
  ↓
incomplete ? → render clarification (○ choix)
  ↓
complete → enrich_question → harmonize → render consultation
```

**Aucune modification** des agents retrieval ni du reranker.

---

## 8. Rendu clarification (`render.py`)

```
### Réponse

La réponse dépend d'informations qui ne figurent pas dans votre question.

Pour vous répondre précisément, j'ai besoin de quelques informations.

**1. Quel est votre objectif principal ?**

○ Investir
○ Créer une entreprise
...
```

---

## 9. Tests (`test_legal_profile.py`)

- TRE → besoin objectif
- Avantages fiscaux → besoin secteur
- Investissement vague → type / localisation / activité
- Exonérations → type personne
- Cumul précis → pas de profiling
- Arbre TRE après réponse « Investir »
- Profil complet avec réponses
- Render clarification vs réponse complète

---

## 10. Extension future

- Brancher `profile_answers` depuis l'UI / conversation multi-tours
- Persister le profil en session utilisateur
- Affiner les arbres par corpus (change seul, douane seule, etc.)
