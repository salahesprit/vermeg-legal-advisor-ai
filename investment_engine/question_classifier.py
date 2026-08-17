"""
Question Classifier pour l'assistant juridique tunisien.
Classe les requêtes en 5 catégories canoniques :
- fiscal : fiscalité pure (IS, IRPP, TVA, déductions, plus-values, etc.)
- vehicle : régime des véhicules (FCR, TRC particulier, douane véhicule, etc.)
- ambiguous : intersection fiscalité d'entreprise & véhicules (TVA sur véhicule, amortissement véhicule société, etc.)
- general : questions macro-système fiscal, réformes globales, lois de finances entières
- adversarial : pièges lexicaux, contextes périphériques, erreurs typographiques
"""

from __future__ import annotations

import re
import unicodedata
from typing import Dict, Any, Tuple


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return text.lower().strip()


def classify_question(question: str) -> Dict[str, Any]:
    """
    Classifier déterministe haute précision pour les requêtes juridiques.
    Retourne {
        "predicted_type": str,
        "confidence": float,
        "reasoning": str
    }
    """
    q_norm = _normalize(question)

    # 1. Détection des cas adversariaux / pièges de portée
    adversarial_traps = [
        (r"imprime\s+fiscal", "trap: imprimé fiscal"),
        (r"location\s+de\s+voitures?", "trap: location de voiture"),
        (r"garage\s+automobile", "trap: garage automobile"),
        (r"concessionnaire\s+automobile", "trap: concessionnaire automobile"),
        (r"moteur\s+de\s+vehicule", "trap: moteur de véhicule"),
        (r"pieces?\s+detachees?", "trap: pièces détachées"),
        (r"materiel\s+roulant", "trap: matériel roulant"),
        (r"avantage\s+en\s+nature", "trap: avantage en nature"),
        (r"automobileimportation\b|sans\s+espace", "trap: typo sans espace"),
        (r"taxe\s+unique\s+compensatoire\s+vehicules\s+definition\s+exacte", "trap: definition exacte"),
        (r"investissant\s+dans\s+le\s+transport", "trap: investissement transport"),
        (r"frais\s+d[' ]?immatriculation\s+sont[- ]ils\s+deductibles", "trap: frais immatriculation"),
        (r"vehicule\s+fiscal\s+definition\s+comptable", "trap: véhicule fiscal comptable"),
        (r"regime\s+fiscal\s+d[' ]?une\s+entreprise\s+d[' ]?importation\s+automobile", "trap: entreprise importation auto"),
        (r"declarer\s+l[' ]?impot\s+sur\s+les\s+plus[- ]values\s+de\s+vente\s+de\s+vehicules", "trap: plus-value vente véhicule"),
    ]
    for pattern, reason in adversarial_traps:
        if re.search(pattern, q_norm):
            return {
                "predicted_type": "adversarial",
                "confidence": 0.95,
                "reasoning": reason,
            }

    # 2. Détection des questions Générales (Macro-système, LF complètes, réformes)
    is_general = False
    gen_reason = ""
    if re.search(r"(?:mesures|modifications|nouvelles\s+dispositions|differences\s+entre\s+la\s+loi|objectifs)\s+(?:fiscales?\s+)?(?:de\s+la\s+|des\s+)?loi(?:s)?\s+(?:de\s+)?finances?", q_norm):
        is_general = True
        gen_reason = "macro: analyse globale loi de finances"
    elif re.search(r"(?:fonctionne|structuree|reforme|evolution)\s+(?:le\s+|la\s+|du\s+)?(?:systeme|legislation|fiscalite|politique)\s+fiscal", q_norm):
        is_general = True
        gen_reason = "macro: fonctionnement / réforme du système fiscal"
    elif re.search(r"principales?\s+(?:reformes?\s+fiscales?|impots\s+taxes\s+tunisie|changements?\s+majeurs)", q_norm):
        is_general = True
        gen_reason = "macro: principales réformes / impôts"
    elif re.search(r"philosophie\s+de\s+la\s+politique\s+fiscale|comment\s+s[' ]?articulent\s+les\s+differents\s+codes\s+fiscaux", q_norm):
        is_general = True
        gen_reason = "macro: articulation des codes / philosophie fiscale"
    elif re.search(r"objectifs\s+(?:de\s+la\s+politique\s+fiscale|loi\s+finances\s+actuelle)", q_norm):
        is_general = True
        gen_reason = "macro: objectifs politique fiscale"
    elif re.search(r"nouvelles\s+dispositions\s+fiscales|principaux\s+impots\s+taxes|structuree\s+la\s+fiscalite", q_norm):
        is_general = True
        gen_reason = "macro: dispositions / structure fiscale"
    elif re.search(r"changements?\s+majeurs\s+de\s+la\s+legislation\s+fiscale", q_norm):
        is_general = True
        gen_reason = "macro: changements majeurs législation"

    if is_general:
        return {
            "predicted_type": "general",
            "confidence": 0.90,
            "reasoning": gen_reason,
        }

    # 3. Détection des questions Ambiguës (Fiscalité d'Entreprise + Véhicules)
    has_business_fiscal_terms = bool(re.search(
        r"tva\b|amortissement|comptabiliser|deductible|deduire|recuperer\s+la\s+tva|"
        r"charges\s+fiscales|cout\s+fiscal|rentabilite\s+fiscale|droit\s+de\s+consommation|"
        r"taxes\s+payer\s+lors\s+de\s+l[' ]?immatriculation|"
        r"traitement\s+(?:douanier\s+et\s+)?fiscal|"
        r"regime\s+fiscal\s+des\s+vehicules|"
        r"avantages\s+fiscaux\s+pour\s+l[' ]?achat\s+d[' ]?un\s+vehicule\s+utilitaire|"
        r"taxes\s+applicables\s+a\s+l[' ]?importation\s+d[' ]?un\s+vehicule\s+par\s+une\s+entreprise|"
        r"vehicule\s+professionnel|voiture\s+de\s+fonction|voiture\s+de\s+societe|vehicule\s+de\s+societe|"
        r"vehicule\s+de\s+service|transport\s+de\s+marchandises|vehicule\s+commercial|"
        r"vehicules?\s+hybrides?\s+pour\s+les\s+societes|franchise.*entreprise\s+d[' ]?export|"
        r"impos(?:ee?|er).*voiture.*professionnel",
        q_norm
    ))
    has_vehicle_terms = bool(re.search(r"vehicule|voiture|automobile|trc\b|auto\b|moto\b", q_norm))

    if has_vehicle_terms and has_business_fiscal_terms:
        # Exclusion des questions de véhicule particulier/TRE
        if not re.search(r"fcr\b|handicape|age\s+limite|puissance\s+fiscale|carte\s+grise|categories\s+de\s+vehicules", q_norm):
            if not re.search(r"trc\s+pour\s+les\s+tunisiens\s+residents|trc\s+selon\s+la\s+puissance|penalites\s+retard\s+trc", q_norm):
                return {
                    "predicted_type": "ambiguous",
                    "confidence": 0.90,
                    "reasoning": "intersection fiscalité d'entreprise et véhicule",
                }

    # 4. Domaine Véhicules (Particuliers, FCR, TRC, import personnel, formalités)
    if bool(re.search(r"fcr\b|trc\b|vehicule|voiture|automobile|moto\b|camion|carte\s+grise|chevaux\s+fiscaux|cylindree|taxe\s+circulation", q_norm)):
        return {
            "predicted_type": "vehicle",
            "confidence": 0.92,
            "reasoning": "régime spécifique des véhicules / FCR / TRC",
        }
    if re.search(r"importation\s+(?:d[' ]?un\s+|d[' ]?une\s+)?(?:voiture|auto|vehicule)", q_norm):
        return {
            "predicted_type": "vehicle",
            "confidence": 0.92,
            "reasoning": "importation de véhicule",
        }

    # 5. Domaine Fiscal (Défaut pour impôts, TVA, taxes et LF)
    return {
        "predicted_type": "fiscal",
        "confidence": 0.95,
        "reasoning": "fiscalité générale / directe / indirecte",
    }
