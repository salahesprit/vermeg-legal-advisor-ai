# AUDIT — Legal User Profiling v2 (Phase 7.1)

## Objectif

Transformer le profilage en entretien juridique progressif :  
identifier d'abord **qui** est l'utilisateur, puis **son besoin**, avant de lancer la fusion.

---

## Architecture hiérarchique (4 niveaux)

```
Niveau 1 — Profil utilisateur       Qui êtes-vous ?
           ↓
Niveau 2 — Situation juridique       Résident / TRE / Non-résident ?
           ↓                         (ou : votre société est Tunisienne / Exportatrice… ?)
Niveau 3 — Objet de la demande      Que souhaitez-vous connaître ?
           ↓                         (Avantages fiscaux / TVA / Changes / Primes…)
Niveau 4 — Contexte                 Seulement si Entrepreneur/Investisseur
             Secteur → Localisation
```

---

## Questions par niveau

### Niveau 1 — `profil_utilisateur`

> Afin de vous orienter vers les textes juridiques les plus adaptés, pouvez-vous préciser votre situation ?

○ Particulier  
○ Salarié  
○ Entrepreneur / Investisseur  
○ Société  
○ Étudiant  
○ Retraité  
○ Autre

### Niveau 2 — Situation juridique

Adaptée au profil choisi :

| Profil            | Question posée                            | Options                                      |
|-------------------|-------------------------------------------|----------------------------------------------|
| Particulier       | Vous êtes :                               | Résident / TRE / Non-résident                |
| Salarié           | Vous êtes :                               | Résident / TRE / Non-résident                |
| Retraité          | Vous êtes :                               | Résident / TRE / Non-résident                |
| Étudiant          | Vous êtes :                               | Résident / TRE / Non-résident                |
| Société           | Votre société est :                       | Tunisienne / Étrangère / Totalement exportatrice / Partiellement exportatrice |
| Entrepreneur      | Vous êtes : (résidence)                   | Résident / TRE / Non-résident                |

### Niveau 3 — `objet_demande`

> Que souhaitez-vous connaître ?

○ Avantages fiscaux  
○ Primes d'investissement  
○ TVA  
○ Douanes  
○ Code des changes  
○ Fiscalité des revenus  
○ Autre

### Niveau 4 — Contexte (Entrepreneur/Investisseur seulement)

`secteur` → Industrie / Agriculture / TIC / Tourisme / Services / Énergie / Autre  
`localisation` → Zone de développement régional / Hors ZDR / Je ne sais pas

---

## Ce qui a été supprimé du profilage initial

| Ancienne option               | Raison                                          |
|-------------------------------|--------------------------------------------------|
| Importation de véhicule       | Cas d'usage, pas un profil utilisateur           |
| Achat immobilier              | Cas d'usage, pas un profil utilisateur           |
| Construction / Projet agricole | Cas d'usage, pas un profil utilisateur          |

Ces éléments peuvent être déduits à partir du profil + objet, ou posés en Niveau 4 si nécessaire.

---

## Règles de court-circuit (réponse directe sans profilage)

| Condition                                                      | Comportement |
|----------------------------------------------------------------|--------------|
| Question longue (≥ 28 mots) + secteur + localisation           | `sufficient` |
| Exportatrice + ZDR ou cumul                                    | `sufficient` |
| Référence à un article / décret / loi de finances             | `sufficient` |
| Objectif + secteur + localisation explicites                   | `sufficient` |
| Exonération spécifique (TVA) + bénéficiaire précis            | `sufficient` |
| Question technique (obligation, procédure, domiciliation…)    | `sufficient` |

---

## Types de profil détectés

| `profile_type`      | Déclencheur                                               | Arbre utilisé     |
|---------------------|-----------------------------------------------------------|-------------------|
| `tre`               | TRE / résident à l'étranger / expatrié / diaspora        | Hiérarchique v2   |
| `fiscal_advantages` | Avantages fiscaux vagues, sans secteur                    | Hiérarchique v2   |
| `investment`        | Investir vague, sans type ni secteur                      | Arbre investment  |
| `exoneration`       | Exonération sans personne précisée                        | Arbre exoneration |
| `generic`           | Introduction personnelle (je suis salarié…) sans signal   | Hiérarchique v2   |
| `sufficient`        | Question précise ou technique                             | Aucun (direct)    |

---

## Fichiers modifiés

| Fichier                                   | Modification                                              |
|-------------------------------------------|-----------------------------------------------------------|
| `investment_engine/legal_profile.py`      | Refonte complète — banque de questions v2, arbre à 4 niveaux |
| `test_legal_profile.py`                   | 21 tests couvrant les 4 niveaux + rétrocompatibilité     |
| `docs/AUDIT-legal-profile-v2.md`          | Ce document                                              |

**Fichiers NON modifiés** : harmonize.py, render.py, base.py, tous les agents, retrieval, embeddings, reranker, BM25, RRF, chunking.

---

## Résultats tests

```
Ran 47 tests in 1.460s
OK
```

21 tests pour le profilage v2 + 26 tests des phases précédentes (rendering, raisonnement, pertinence) = **47 tests, 0 échec**.

---

## Exemple de dialogue attendu

```
Utilisateur : Je suis un Tunisien Résidant à l'Étranger.

Assistant :
Afin de vous orienter vers les textes juridiques les plus adaptés,
pouvez-vous préciser votre situation ?

○ Particulier
○ Salarié
○ Entrepreneur / Investisseur
○ Société
○ Étudiant
○ Retraité

Utilisateur : Salarié.

Assistant :
Vous êtes :

○ Résident en Tunisie
○ Tunisien Résidant à l'Étranger (TRE)
○ Non-résident

Utilisateur : TRE.

Assistant :
Que souhaitez-vous connaître ?

○ Avantages fiscaux
○ Primes d'investissement
○ TVA
○ Douanes
○ Code des changes
○ Fiscalité des revenus

→ Lancement de la recherche avec profil complet.
```
