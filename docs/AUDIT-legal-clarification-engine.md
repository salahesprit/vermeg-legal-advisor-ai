# AUDIT — Legal Clarification Engine (Phase 8)

## Objectif

Doter le moteur d'une intelligence autonome pour décider :

- `READY_TO_SEARCH` → la question est suffisamment précise, lancer le retrieval.
- `NEED_CLARIFICATION` → des informations sont manquantes, poser **UNE seule** question.

Le retrieval n'est lancé que lorsque le contexte est jugé suffisant.

---

## Fichiers créés

| Fichier | Rôle |
|---------|------|
| `investment_engine/legal_clarification.py` | Moteur complet |
| `test_legal_clarification.py` | 25 tests |
| `docs/AUDIT-legal-clarification-engine.md` | Ce document |

**Fichiers non modifiés** : `legal_profile.py`, `harmonize.py`, `Query_assistant.py`, retrieval, agents, renderer, embeddings, BM25, RRF, reranker, chunking.

---

## Architecture

```
Question utilisateur + context (réponses collectées)
           ↓
    LegalClarificationEngine.analyze_question()
           ↓
    ┌──────────────────────────────────────────┐
    │ 1. Extraction des entités identifiées     │
    │ 2. Détection intent + topic               │
    │ 3. Test de précision suffisante           │
    └──────────────────────────────────────────┘
           ↓
    ┌─────────────────────┐    ┌────────────────────────┐
    │  READY_TO_SEARCH    │    │   NEED_CLARIFICATION    │
    │  enriched_question  │    │   next_question (UNE)  │
    │  → Retrieval        │    │   → Affiché à l'user   │
    └─────────────────────┘    └────────────────────────┘
```

---

## Structure `LegalQuestionAnalysis`

| Champ | Type | Description |
|-------|------|-------------|
| `question` | str | Question originale |
| `status` | str | `READY_TO_SEARCH` ou `NEED_CLARIFICATION` |
| `intent` | str | TRE / investissement / TVA / exoneration / fiscal / change / general |
| `topic` | str | Sujet principal détecté |
| `identified_entities` | List[str] | Entités déjà connues (TRE, exportateur, ZDR…) |
| `missing_information` | List[str] | Champs manquants (noms des champs) |
| `confidence` | float | Score 0.0–1.0 |
| `next_question` | ClarificationQuestion? | UNE seule question + options |
| `enriched_question` | str | Question originale + contexte collecté |

---

## Structure `ClarificationQuestion`

| Champ | Description |
|-------|-------------|
| `field_id` | Identifiant interne du champ (ex: `secteur_investissement`) |
| `prompt` | Texte de la question posée à l'utilisateur |
| `options` | Liste des réponses possibles |

---

## Règles de précision (READY_TO_SEARCH automatique)

| Condition | Exemple |
|-----------|---------|
| Référence légale (article, loi, décret) | « Art. 19 loi 2016-71 » |
| Exportatrice + ZDR ou cumul | « Entreprise totalement exportatrice en ZDR » |
| Exonération d'un impôt nommé | « Exonération de TVA pour exportateurs » |
| Entité spécifique (startup, PPP, zone franche) | « Avantages pour une startup » |
| Secteur + localisation dans la question | « Industrie en ZDR » |
| Question longue (≥ 25 mots) + ≥ 3 entités | Contexte riche |
| Contexte : secteur + localisation collectés | Via réponses précédentes |
| Contexte : profil + objet (non investissement) | TRE + Salarié + Avantages fiscaux |

---

## Arbres de clarification par intent

### TRE
```
TRE détecté
  ↓ profil_utilisateur manquant ?  → « Quel est votre profil ? »
  ↓ objet_fiscal manquant ?        → « Que souhaitez-vous connaître ? »
  ↓ objet = investissement/prime ?
      ↓ secteur manquant ?         → « Dans quel secteur ? »
      ↓ localisation manquante ?   → « ZDR ou Hors ZDR ? »
  → READY_TO_SEARCH
```

### Investissement
```
  ↓ type_investissement ?   → « Quel type d'investissement ? »
  ↓ secteur manquant ?      → « Dans quel secteur ? »
  ↓ localisation manquante ?→ « ZDR ou Hors ZDR ? »
  → READY_TO_SEARCH
```

### Exonération
```
  ↓ type_exoneration ?  → « De quelle exonération s'agit-il ? (TVA / IS / Douane…) »
  → READY_TO_SEARCH
```

### Code des changes
```
  ↓ statut_residence ?  → « Vous êtes : Résident / TRE / Non-résident »
  → READY_TO_SEARCH
```

### Fiscal général
```
  ↓ profil_utilisateur ? → « Quel est votre profil ? »
  ↓ objet_fiscal ?       → « Que souhaitez-vous connaître ? »
  → READY_TO_SEARCH
```

---

## Règles UX strictes

| Règle | Implémentation |
|-------|---------------|
| Une seule question à la fois | `next_question` est toujours un objet unique |
| Pas de question sur un champ déjà répondu | Vérification `answered(field)` sur le contexte |
| Pas de question inutile | Les champs niveau 4 (secteur/localisation) ne sont demandés que si l'objet le justifie |
| Question la plus informative d'abord | Priorité : profil → objet → secteur → localisation |

---

## Orchestration dans `investment_assistant.py`

```
Question utilisateur
  ↓
analyze_question(question, context)
  ↓
NEED_CLARIFICATION → afficher next_question → collecter réponse → context[field_id] = réponse
  ↓ (re-boucle)
READY_TO_SEARCH → enriched_question → answer_with_geographic_coherence(enriched_question)
```

---

## Résultats tests

```
Ran 72 tests in 2.049s
OK
```

25 tests Phase 8 + 47 tests phases précédentes = **72 tests, 0 échec**.

---

## Exemples de dialogue

### TRE salarié

```
Utilisateur : Comme TRE quels sont mes avantages ?

→ NEED_CLARIFICATION
Question : Pouvez-vous préciser votre profil ?
○ Particulier  ○ Salarié  ○ Entrepreneur / Investisseur  ○ Société  ○ Étudiant  ○ Retraité

Utilisateur : Salarié.

→ NEED_CLARIFICATION
Question : Que souhaitez-vous connaître ?
○ Avantages fiscaux  ○ Code des changes  ○ Fiscalité des revenus  ○ TVA  ○ Douanes

Utilisateur : Avantages fiscaux.

→ READY_TO_SEARCH
enriched_question : "Comme TRE quels sont mes avantages ? Profil : Salarié. Objet : Avantages fiscaux."
→ Retrieval → Fusion → Réponse
```

### Investissement progressif

```
Utilisateur : Je souhaite investir.

→ Quel type d'investissement ? (Création / Extension / Exportateur / Startup / PPP)

Utilisateur : Création de société.

→ Dans quel secteur ? (Industrie / Agriculture / TIC / Tourisme / Services / Énergie)

Utilisateur : Industrie.

→ ZDR ou Hors ZDR ?

Utilisateur : Oui (ZDR).

→ READY_TO_SEARCH
```

### Exonération ciblée

```
Utilisateur : Puis-je bénéficier d'une exonération ?

→ De quelle exonération s'agit-il ?
○ TVA  ○ Impôt sur les sociétés (IS)  ○ Droits de douane  ○ Droits d'enregistrement

Utilisateur : TVA.

→ READY_TO_SEARCH
```

### Question déjà précise (aucune question)

```
Utilisateur : Exonération TVA exportateurs.
→ READY_TO_SEARCH (immédiat, 0 question)

Utilisateur : Entreprise totalement exportatrice en ZDR — quels avantages ?
→ READY_TO_SEARCH (immédiat, 0 question)
```
