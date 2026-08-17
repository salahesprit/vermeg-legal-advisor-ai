"""Dossier juridique du demandeur — structure centrale du raisonnement.

Chaque fait possède une origine (certitude) :
  EXPLICIT  — mention directe dans la question
  DEDUCED   — déduit juridiquement (règle métier ou chaîne légale)
  INFERRED  — probable (inférence faible)
  ASSUMED   — jamais utilisé
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from investment_engine.agents.legal_intent import LegalIntent
from investment_engine.agents.legal_profile_extractor import LegalUserProfile

EXPLICIT = "EXPLICIT"
DEDUCED = "DEDUCED"
INFERRED = "INFERRED"
ASSUMED = "ASSUMED"

_CERTAINTY_RANK = {
    EXPLICIT: 3,
    DEDUCED: 2,
    INFERRED: 1,
    ASSUMED: 0,
}


@dataclass
class CaseFact:
    """Fait juridique établi dans le dossier."""

    key: str
    label: str
    certainty: str = EXPLICIT
    derived_from: List[str] = field(default_factory=list)
    rule_id: str = ""
    confirmed_by_advantage: str = ""

    def is_established(self, min_certainty: str = INFERRED) -> bool:
        return _CERTAINTY_RANK.get(self.certainty, 0) >= _CERTAINTY_RANK.get(min_certainty, 0)


@dataclass
class LegalCase:
    """Dossier juridique complet — base unique pour l'évaluation des avantages."""

    question: str = ""
    profile: Optional[LegalUserProfile] = None
    intent: Optional[LegalIntent] = None
    facts: Dict[str, CaseFact] = field(default_factory=dict)
    negated: Set[str] = field(default_factory=set)
    shared_narratives: List[str] = field(default_factory=list)

    # Vues agrégées (miroir des faits actifs)
    investment_status: bool = False
    project_status: bool = False
    business_status: bool = False
    economic_activity: bool = False
    location_zdr: bool = False
    company_type_industry: bool = False
    sector_industry: bool = False
    export_status: bool = False
    import_status: bool = False
    foreign_exchange: bool = False
    tax_status: bool = False
    tourism: bool = False
    renewable_energy: bool = False
    startup: bool = False
    sme: bool = False

    def set_fact(
        self,
        key: str,
        label: str,
        certainty: str,
        *,
        derived_from: Optional[List[str]] = None,
        rule_id: str = "",
        confirmed_by_advantage: str = "",
    ) -> None:
        if key in self.negated:
            return
        existing = self.facts.get(key)
        rank_new = _CERTAINTY_RANK.get(certainty, 0)
        if existing and _CERTAINTY_RANK.get(existing.certainty, 0) >= rank_new:
            if confirmed_by_advantage and not existing.confirmed_by_advantage:
                existing.confirmed_by_advantage = confirmed_by_advantage
            return
        self.facts[key] = CaseFact(
            key=key,
            label=label,
            certainty=certainty,
            derived_from=list(derived_from or []),
            rule_id=rule_id,
            confirmed_by_advantage=confirmed_by_advantage,
        )
        self._sync_intent_field(key, True)
        self._refresh_status_views()

    def remove_fact(self, key: str) -> None:
        self.facts.pop(key, None)
        self._sync_intent_field(key, False)
        self._refresh_status_views()

    def negate(self, *keys: str) -> None:
        for key in keys:
            self.negated.add(key)
            self.facts.pop(key, None)
            self._sync_intent_field(key, False)
        self._refresh_status_views()

    def has(self, key: str, min_certainty: str = INFERRED) -> bool:
        if key in self.negated:
            return False
        aliases = _KEY_ALIASES.get(key, (key,))
        for alias in aliases:
            if alias in self.negated:
                return False
            fact = self.facts.get(alias)
            if fact and fact.is_established(min_certainty):
                return True
        if self.intent and self.intent.has(key):
            return True
        return False

    def get_fact(self, key: str) -> Optional[CaseFact]:
        for alias in _KEY_ALIASES.get(key, (key,)):
            fact = self.facts.get(alias)
            if fact:
                return fact
        return None

    def get_certainty(self, key: str) -> Optional[str]:
        fact = self.get_fact(key)
        return fact.certainty if fact else None

    def established_keys(self, min_certainty: str = INFERRED) -> List[str]:
        order = _FACT_DISPLAY_ORDER
        out: List[str] = []
        seen: Set[str] = set()
        for key in order:
            if self.has(key, min_certainty) and key not in seen:
                out.append(key)
                seen.add(key)
        for key in sorted(self.facts):
            if key not in seen and self.has(key, min_certainty):
                out.append(key)
                seen.add(key)
        return out

    def explicit_keys(self) -> List[str]:
        return [k for k, f in self.facts.items() if f.certainty == EXPLICIT]

    def deduced_keys(self) -> List[str]:
        return [k for k, f in self.facts.items() if f.certainty == DEDUCED]

    def has_economic_context(self) -> bool:
        """True si un projet ou une activité économique est établi dans le dossier."""
        return any(self.has(k) for k in _ECONOMIC_CONTEXT_KEYS)

    def missing_facts(self) -> List[str]:
        """Faits juridiques encore absents du dossier."""
        return [k for k in CLARIFIABLE_FACT_KEYS if not self.has(k)]

    def fact_blocking_scores(
        self,
        advantage_requirements: Optional[List[Tuple[str, Tuple[str, ...]]]] = None,
    ) -> Dict[str, int]:
        """Nombre d'avantages canoniques bloqués par l'absence de chaque fait."""
        from investment_engine.agents.legal_interview import (
            CANONICAL_ADVANTAGE_REQUIREMENTS,
            LEGAL_FACT_WEIGHTS,
            compute_blocking_fact_scores,
        )

        if advantage_requirements is None:
            progression = compute_blocking_fact_scores(self)
            return {k: v.advantages_blocked for k, v in progression.items()}

        catalog = advantage_requirements
        scores: Dict[str, int] = {k: 0 for k in CLARIFIABLE_FACT_KEYS}

        for _label, hard_reqs in catalog:
            missing_reqs = [r for r in hard_reqs if not self.has(r)]
            for key in missing_reqs:
                if key in scores:
                    scores[key] += 1
                elif key == "equipment_purchase" and "import_activity" in scores:
                    scores["import_activity"] += 1

        return scores

    def which_missing_fact_blocks_the_most_advantages(
        self,
        advantage_requirements: Optional[List[Tuple[str, Tuple[str, ...]]]] = None,
    ) -> Optional[str]:
        """Fait manquant maximisant la progression juridique (poids × blocages)."""
        from investment_engine.agents.legal_interview import (
            which_missing_fact_maximizes_legal_progression,
        )

        if advantage_requirements is None:
            return which_missing_fact_maximizes_legal_progression(self)

        scores = self.fact_blocking_scores(advantage_requirements)
        candidates = [(k, v) for k, v in scores.items() if v > 0 and not self.has(k)]
        if not candidates:
            return None
        from investment_engine.agents.legal_interview import LEGAL_FACT_WEIGHTS

        candidates.sort(
            key=lambda x: (-LEGAL_FACT_WEIGHTS.get(x[0], 0), -x[1], x[0]),
        )
        return candidates[0][0]

    def missing_facts_blocking_advantages(self) -> List[str]:
        """Faits manquants qui bloquent au moins un avantage canonique."""
        scores = self.fact_blocking_scores()
        return [k for k, v in scores.items() if v > 0 and not self.has(k)]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "question": self.question,
            "facts": {k: v.label for k, v in self.facts.items()},
            "certainties": {k: v.certainty for k, v in self.facts.items()},
            "investment_status": self.investment_status,
            "location_zdr": self.location_zdr,
        }

    def _sync_intent_field(self, key: str, value: bool) -> None:
        if not self.intent:
            return
        attr = _INTENT_FIELD_MAP.get(key, key)
        if hasattr(self.intent, attr):
            setattr(self.intent, attr, value)

    def _refresh_status_views(self) -> None:
        self.investment_status = self.has("investment")
        self.project_status = self.has("business_project") or self.has("investment")
        self.business_status = self.has("company_creation") or self.has("business_project")
        self.economic_activity = self.has("economic_activity")
        self.location_zdr = self.has("regional_development_zone")
        self.company_type_industry = self.has("industry_project")
        self.sector_industry = self.has("industry_project")
        self.export_status = self.has("export")
        self.import_status = self.has("import_activity")
        self.foreign_exchange = self.has("exchange") or self.has("own_foreign_currency")
        self.tax_status = self.has("tax")
        self.tourism = self.has("tourism_project")
        self.renewable_energy = self.has("renewable_energy")
        self.startup = self.has("startup")
        self.sme = self.has("sme")


_KEY_ALIASES: Dict[str, tuple] = {
    "tourism": ("tourism_project",),
    "tourism_project": ("tourism_project",),
    "industry": ("industry_project",),
    "industry_project": ("industry_project",),
    "zdr": ("regional_development_zone",),
    "regional_development_zone": ("regional_development_zone",),
    "import": ("import_activity",),
    "import_activity": ("import_activity",),
    "SME": ("sme",),
    "sme": ("sme",),
    "foreign_exchange": ("exchange", "foreign_currency", "own_foreign_currency"),
    "foreign_currency": ("foreign_currency", "own_foreign_currency"),
    "code_changes": ("code_changes", "exchange"),
    "export": ("export",),
    "investment": ("investment",),
    "company_creation": ("company_creation",),
    "equipment_purchase": ("equipment_purchase",),
    "economic_activity": ("economic_activity",),
    "business_project": ("business_project",),
    "study_project": ("study_project",),
    "value_added_growth": ("value_added_growth",),
    "tre": ("tre",),
    "personal": ("personal",),
    "salary": ("salary",),
    "retirement": ("retirement",),
    "customs": ("customs",),
    "equipment_eligibility": ("equipment_eligibility",),
    "admin_authorization": ("admin_authorization",),
}

_INTENT_FIELD_MAP: Dict[str, str] = {
    "SME": "sme",
    "VAT": "vat",
}

_FACT_DISPLAY_ORDER: tuple = (
    "tre",
    "personal",
    "company_creation",
    "industry_project",
    "economic_activity",
    "investment",
    "business_project",
    "regional_development_zone",
    "equipment_purchase",
    "import_activity",
    "export",
    "sme",
    "startup",
    "own_foreign_currency",
    "code_changes",
    "exchange",
    "tourism_project",
    "study_project",
    "value_added_growth",
    "agriculture",
    "renewable_energy",
)

# Faits clarifiables — utilisés pour le guidage adaptatif
CLARIFIABLE_FACT_KEYS: Tuple[str, ...] = (
    "investment",
    "company_creation",
    "tourism_project",
    "industry_project",
    "regional_development_zone",
    "export",
    "sme",
    "startup",
    "agriculture",
    "renewable_energy",
    "study_project",
    "value_added_growth",
    "equipment_purchase",
    "import_activity",
)

_ECONOMIC_CONTEXT_KEYS: Tuple[str, ...] = (
    "investment",
    "company_creation",
    "tourism_project",
    "industry_project",
    "export",
    "sme",
    "startup",
    "equipment_purchase",
    "agriculture",
    "renewable_energy",
)
