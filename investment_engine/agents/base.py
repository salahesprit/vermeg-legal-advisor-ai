"""Contrat commun des agents juridiques spécialisés."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from investment_engine.compact_report import LegalFacts
from investment_engine.domain_detection import LegalDomain


@dataclass
class AgentResult:
    """Sortie structurée d'un agent (retrieval + extraction, sans fusion ni SLM)."""

    domain: LegalDomain
    question: str
    facts: LegalFacts
    articles: List[Dict[str, Any]] = field(default_factory=list)
    sources: List[str] = field(default_factory=list)
    rich_extraction: Dict[str, Any] = field(default_factory=dict)
    intent: Dict[str, Any] = field(default_factory=dict)
    collections_queried: List[str] = field(default_factory=list)
    has_exploitable_content: bool = False
    # Ephemeral Architecture-C transport only — NOT a KG / dual-track channel.
    procedure_payloads: List[Any] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """JSON sérialisable pour le Fusion Agent."""
        return {
            "domain": self.domain,
            "question": self.question,
            "facts": self.facts.to_dict() if hasattr(self.facts, "to_dict") else {},
            "sources": list(self.sources),
            "rich_extraction": dict(self.rich_extraction),
            "collections_queried": list(self.collections_queried),
            "has_exploitable_content": self.has_exploitable_content,
            "articles_count": len(self.articles),
            "procedure_payloads_count": len(self.procedure_payloads or []),
        }


@dataclass
class LegalFactEntry:
    """Fait juridique structuré avec provenance multi-domaine."""

    text: str
    domains: List[LegalDomain] = field(default_factory=list)
    sources: List[str] = field(default_factory=list)
    conditions: List[str] = field(default_factory=list)
    fact_type: str = "other"
    category: str = "other"
    label: str = ""
    nature: str = ""
    description: str = ""
    beneficiaries: List[str] = field(default_factory=list)
    exceptions: List[str] = field(default_factory=list)
    relevance: float = 0.5
    question_match: bool = False
    question_score: float = 0.5
    importance: float = 0.5
    score: float = 0.5
    legal_relevance_score: float = 0.0
    legal_specificity: str = ""
    applicability_status: str = ""
    applicability_reason: str = ""
    unsatisfied_conditions: List[str] = field(default_factory=list)
    applicability_score: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "text": self.text,
            "domains": list(self.domains),
            "sources": list(self.sources),
            "conditions": list(self.conditions),
            "fact_type": self.fact_type,
            "category": self.category,
            "label": self.label,
            "nature": self.nature,
            "description": self.description,
            "beneficiaries": list(self.beneficiaries),
            "exceptions": list(self.exceptions),
            "relevance": self.relevance,
            "question_match": self.question_match,
            "question_score": self.question_score,
            "importance": self.importance,
            "score": self.score,
            "legal_relevance_score": self.legal_relevance_score,
            "legal_specificity": self.legal_specificity,
            "applicability_status": self.applicability_status,
            "applicability_reason": self.applicability_reason,
            "unsatisfied_conditions": list(self.unsatisfied_conditions),
            "applicability_score": self.applicability_score,
        }


class LegalSpecificity:
    """Niveau de précision juridique d'un fait."""

    HIGH: str = "HIGH"
    LOW: str = "LOW"
    MEDIUM: str = "MEDIUM"


@dataclass
class ProfileQuestion:
    """Question de clarification pour compléter le profil utilisateur."""

    id: str
    prompt: str
    options: List[str] = field(default_factory=list)
    priority: int = 1

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "prompt": self.prompt,
            "options": list(self.options),
            "priority": self.priority,
        }


@dataclass
class LegalProfile:
    """Profil juridique utilisateur — statut et informations manquantes."""

    status: str = "incomplete"
    profile_type: str = "sufficient"
    issue: str = ""
    missing_information: List[str] = field(default_factory=list)
    questions: List[ProfileQuestion] = field(default_factory=list)
    answers: Dict[str, str] = field(default_factory=dict)
    confidence: float = 0.5

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "profile_type": self.profile_type,
            "issue": self.issue,
            "missing_information": list(self.missing_information),
            "questions": [q.to_dict() for q in self.questions],
            "answers": dict(self.answers),
            "confidence": self.confidence,
        }


@dataclass
class BusinessSynthesis:
    """Synthèse métier structurée — répond aux questions clés du client."""

    advantages_summary: str = ""
    why_summary: str = ""
    conditions_summary: str = ""
    limits_summary: str = ""
    key_advantages: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "advantages_summary": self.advantages_summary,
            "why_summary": self.why_summary,
            "conditions_summary": self.conditions_summary,
            "limits_summary": self.limits_summary,
            "key_advantages": list(self.key_advantages),
        }


@dataclass
class LegalEvidence:
    """Preuve juridique rattachée à une conclusion."""

    citation: str
    supports: str = ""
    domain: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "citation": self.citation,
            "supports": self.supports,
            "domain": self.domain,
        }


@dataclass
class AdvantageApplicability:
    """Justification de l'applicabilité d'un avantage retenu."""

    advantage_label: str
    applicable_because: List[str] = field(default_factory=list)
    evidence: List[LegalEvidence] = field(default_factory=list)
    status: str = "APPLICABLE"
    legal_conditions: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "advantage_label": self.advantage_label,
            "applicable_because": list(self.applicable_because),
            "evidence": [e.to_dict() for e in self.evidence],
            "status": self.status,
            "legal_conditions": list(self.legal_conditions),
        }


@dataclass
class ExchangeReasoningSummary:
    """Résumé exchange rattaché au raisonnement juridique."""

    active: bool = False
    summary: str = ""
    obligations: List[str] = field(default_factory=list)
    prohibitions: List[str] = field(default_factory=list)
    authorizations: List[str] = field(default_factory=list)
    procedures: List[str] = field(default_factory=list)
    documents: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "active": self.active,
            "summary": self.summary,
            "obligations": list(self.obligations),
            "prohibitions": list(self.prohibitions),
            "authorizations": list(self.authorizations),
            "procedures": list(self.procedures),
            "documents": list(self.documents),
        }


@dataclass
class ConditionalAdvantage:
    """Avantage juridiquement identifié mais non confirmé (conditions manquantes)."""

    advantage_label: str
    reason: str = ""
    unsatisfied_conditions: List[str] = field(default_factory=list)
    sources: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "advantage_label": self.advantage_label,
            "reason": self.reason,
            "unsatisfied_conditions": list(self.unsatisfied_conditions),
            "sources": list(self.sources),
        }


@dataclass
class ReservedAdvantage:
    """Avantage applicable sous réserve — exigences administratives non vérifiables."""

    advantage_label: str
    reason: str = ""
    established_facts: List[str] = field(default_factory=list)
    administrative_conditions: List[str] = field(default_factory=list)
    sources: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "advantage_label": self.advantage_label,
            "reason": self.reason,
            "established_facts": list(self.established_facts),
            "administrative_conditions": list(self.administrative_conditions),
            "sources": list(self.sources),
        }


@dataclass
class ExclusionReasoning:
    """Justification du rejet d'un avantage."""

    advantage_label: str
    reasons: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "advantage_label": self.advantage_label,
            "reasons": list(self.reasons),
        }


@dataclass
class CumulAnalysis:
    """Analyse argumentée du cumul de régimes."""

    summary: str = ""
    reasoning: List[str] = field(default_factory=list)
    evidence: List[LegalEvidence] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "summary": self.summary,
            "reasoning": list(self.reasoning),
            "evidence": [e.to_dict() for e in self.evidence],
        }


@dataclass
class LegalRisk:
    """Risque juridique identifié."""

    description: str
    category: str = ""

    def to_dict(self) -> Dict[str, str]:
        return {"description": self.description, "category": self.category}


@dataclass
class ConflictReasoning:
    """Conflit potentiel entre textes."""

    text_a: str
    text_b: str
    conflict_nature: str
    recommendation: str
    alert: str = "Un conflit potentiel a été identifié."

    def to_dict(self) -> Dict[str, str]:
        return {
            "text_a": self.text_a,
            "text_b": self.text_b,
            "conflict_nature": self.conflict_nature,
            "recommendation": self.recommendation,
            "alert": self.alert,
        }


@dataclass
class LegalOpinion:
    """Avis juridique structuré."""

    avis: str = ""
    analyse: List[str] = field(default_factory=list)
    fondement: List[LegalEvidence] = field(default_factory=list)
    risques: List[str] = field(default_factory=list)
    conclusion: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "avis": self.avis,
            "analyse": list(self.analyse),
            "fondement": [e.to_dict() for e in self.fondement],
            "risques": list(self.risques),
            "conclusion": list(self.conclusion),
        }


@dataclass
class LegalCaseSummary:
    """Résumé du dossier juridique du demandeur."""

    dossier_intro: List[str] = field(default_factory=list)
    shared_narratives: List[str] = field(default_factory=list)
    established_facts: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "dossier_intro": list(self.dossier_intro),
            "shared_narratives": list(self.shared_narratives),
            "established_facts": list(self.established_facts),
        }


@dataclass
class LegalReasoning:
    """Raisonnement juridique complet — consultation argumentée."""

    issue: str = ""
    applicable_texts: List[str] = field(default_factory=list)
    analysis: List[str] = field(default_factory=list)
    conditions: List[str] = field(default_factory=list)
    limitations: List[str] = field(default_factory=list)
    conclusion: List[str] = field(default_factory=list)
    confidence: str = ""
    advantage_applicability: List[AdvantageApplicability] = field(default_factory=list)
    conditional_advantages: List[ConditionalAdvantage] = field(default_factory=list)
    reserved_advantages: List[ReservedAdvantage] = field(default_factory=list)
    non_applicable_advantages: List[ConditionalAdvantage] = field(default_factory=list)
    exchange_reasoning: Optional[ExchangeReasoningSummary] = None
    exclusions: List[ExclusionReasoning] = field(default_factory=list)
    cumul_analysis: Optional[CumulAnalysis] = None
    risks: List[LegalRisk] = field(default_factory=list)
    conflicts: List[ConflictReasoning] = field(default_factory=list)
    legal_opinion: Optional[LegalOpinion] = None
    case_summary: Optional[LegalCaseSummary] = None
    legal_report: Optional[Any] = None  # LegalReport — évite import circulaire
    procedure_flow: Optional[Any] = None  # ProcedureFlow — procédures administratives

    def to_dict(self) -> Dict[str, Any]:
        return {
            "issue": self.issue,
            "applicable_texts": list(self.applicable_texts),
            "analysis": list(self.analysis),
            "conditions": list(self.conditions),
            "limitations": list(self.limitations),
            "conclusion": list(self.conclusion),
            "confidence": self.confidence,
            "advantage_applicability": [a.to_dict() for a in self.advantage_applicability],
            "conditional_advantages": [c.to_dict() for c in self.conditional_advantages],
            "reserved_advantages": [c.to_dict() for c in self.reserved_advantages],
            "non_applicable_advantages": [c.to_dict() for c in self.non_applicable_advantages],
            "exchange_reasoning": (
                self.exchange_reasoning.to_dict() if self.exchange_reasoning else None
            ),
            "exclusions": [e.to_dict() for e in self.exclusions],
            "cumul_analysis": self.cumul_analysis.to_dict() if self.cumul_analysis else None,
            "risks": [r.to_dict() for r in self.risks],
            "conflicts": [c.to_dict() for c in self.conflicts],
            "legal_opinion": self.legal_opinion.to_dict() if self.legal_opinion else None,
            "case_summary": self.case_summary.to_dict() if self.case_summary else None,
            "legal_report": self.legal_report.to_dict() if self.legal_report else None,
            "procedure_flow": (
                self.procedure_flow.to_dict()
                if self.procedure_flow is not None and hasattr(self.procedure_flow, "to_dict")
                else self.procedure_flow
            ),
        }


@dataclass
class CoverageReport:
    """Indice de couverture documentaire du graphe."""

    domain_status: Dict[str, bool] = field(default_factory=dict)
    articles_used: int = 0
    conflicts_count: int = 0
    level: str = "modéré"
    summary: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "domain_status": dict(self.domain_status),
            "articles_used": self.articles_used,
            "conflicts_count": self.conflicts_count,
            "level": self.level,
            "summary": self.summary,
        }


@dataclass
class MergedResult:
    """Objet unique produit par le Fusion Agent — aucune recherche, aucun SLM."""

    question: str
    domains: List[LegalDomain] = field(default_factory=list)
    agent_results: List[AgentResult] = field(default_factory=list)
    articles: List[Dict[str, Any]] = field(default_factory=list)
    facts: LegalFacts = field(default_factory=LegalFacts)
    sources: List[str] = field(default_factory=list)
    collections_queried: List[str] = field(default_factory=list)
    sections: Dict[str, List[str]] = field(default_factory=dict)
    merged_advantages: List[LegalFactEntry] = field(default_factory=list)
    conflicts: List[str] = field(default_factory=list)
    has_exploitable_content: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "question": self.question,
            "domains": list(self.domains),
            "facts": self.facts.to_dict() if hasattr(self.facts, "to_dict") else {},
            "sources": list(self.sources),
            "sections": {k: list(v) for k, v in self.sections.items()},
            "merged_advantages": [a.to_dict() for a in self.merged_advantages],
            "conflicts": list(self.conflicts),
            "collections_queried": list(self.collections_queried),
            "has_exploitable_content": self.has_exploitable_content,
            "articles_count": len(self.articles),
            "agents": [r.to_dict() for r in self.agent_results],
        }


@dataclass
class CrossReference:
    """Lien transversal entre deux corpus juridiques."""

    relation: str
    source_domain: str
    target_domain: str
    description: str

    def to_dict(self) -> Dict[str, str]:
        return {
            "source_domain": self.source_domain,
            "target_domain": self.target_domain,
            "description": self.description,
        }


@dataclass
class LegalEvent:
    """Échéance ou délai extrait des faits."""

    label: str
    detail: str
    domain: Optional[str] = None

    def to_dict(self) -> Dict[str, Optional[str]]:
        return {"label": self.label, "detail": self.detail, "domain": self.domain}


@dataclass
class ArticleBlock:
    """Faits regroupés par article juridique."""

    article_ref: str
    document_title: str = ""
    advantages: List[LegalFactEntry] = field(default_factory=list)
    conditions: List[LegalFactEntry] = field(default_factory=list)
    limits: List[LegalFactEntry] = field(default_factory=list)
    obligations: List[LegalFactEntry] = field(default_factory=list)
    sources: List[str] = field(default_factory=list)

    @property
    def has_content(self) -> bool:
        return bool(self.advantages or self.conditions or self.limits or self.obligations)

    @property
    def has_advantages(self) -> bool:
        return bool(self.advantages)

    @property
    def is_substantive(self) -> bool:
        """Bloc exploitable pour le fondement juridique (pas sources seules)."""
        return self.has_content

    def to_dict(self) -> Dict[str, Any]:
        return {
            "article_ref": self.article_ref,
            "document_title": self.document_title,
            "advantages": [a.to_dict() for a in self.advantages],
            "conditions": [c.to_dict() for c in self.conditions],
            "limits": [x.to_dict() for x in self.limits],
            "obligations": [o.to_dict() for o in self.obligations],
            "sources": list(self.sources),
        }


@dataclass
class AdvantageTier:
    """Niveau de pertinence d'un groupe d'avantages."""

    tier: str
    label: str
    stars: str = ""
    entries: List[LegalFactEntry] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tier": self.tier,
            "label": self.label,
            "stars": self.stars,
            "entries": [e.to_dict() for e in self.entries],
        }


@dataclass
class CumulCondition:
    """Compatibilité entre textes pour une question de cumul."""

    status: str
    label: str
    description: str = ""
    domains: List[str] = field(default_factory=list)
    sources: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "label": self.label,
            "description": self.description,
            "domains": list(self.domains),
            "sources": list(self.sources),
        }


@dataclass
class LegalConflictDetail:
    """Conflit juridique structuré entre deux dispositions."""

    text_a: str
    text_b: str
    conflict_nature: str
    sources_a: List[str] = field(default_factory=list)
    sources_b: List[str] = field(default_factory=list)
    domains: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "text_a": self.text_a,
            "text_b": self.text_b,
            "conflict_nature": self.conflict_nature,
            "sources_a": list(self.sources_a),
            "sources_b": list(self.sources_b),
            "domains": list(self.domains),
        }


@dataclass
class LegalConfidence:
    """Score global de confiance juridique."""

    level: str
    score: float
    summary: str
    factors: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "level": self.level,
            "score": self.score,
            "summary": self.summary,
            "factors": dict(self.factors),
        }


@dataclass
class Conflict:
    """Conflit ou divergence entre textes de domaines différents."""

    conflict_type: str
    domains: List[str]
    description: str
    details: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "conflict_type": self.conflict_type,
            "domains": list(self.domains),
            "description": self.description,
            "details": list(self.details),
        }


@dataclass
class ProjectContext:
    """Profil projet / personne déduit de la question (sans SLM)."""

    label: str
    traits: List[str] = field(default_factory=list)
    person_profile: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "label": self.label,
            "traits": list(self.traits),
            "person_profile": list(self.person_profile),
        }


@dataclass
class DomainKnowledge:
    """Vue harmonisée d'un corpus juridique."""

    domain: LegalDomain
    title: str
    advantages: List[LegalFactEntry] = field(default_factory=list)
    obligations: List[LegalFactEntry] = field(default_factory=list)
    conditions: List[LegalFactEntry] = field(default_factory=list)
    restrictions: List[LegalFactEntry] = field(default_factory=list)
    loss_of_benefits: List[LegalFactEntry] = field(default_factory=list)
    sanctions: List[LegalFactEntry] = field(default_factory=list)
    beneficiaries: List[LegalFactEntry] = field(default_factory=list)
    queried: bool = True

    @property
    def has_content(self) -> bool:
        return bool(
            self.advantages or self.obligations or self.conditions
            or self.restrictions or self.loss_of_benefits or self.sanctions
            or self.beneficiaries
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "domain": self.domain,
            "title": self.title,
            "has_content": self.has_content,
            "advantages": [a.to_dict() for a in self.advantages],
            "obligations": [o.to_dict() for o in self.obligations],
            "conditions": [c.to_dict() for c in self.conditions],
            "restrictions": [r.to_dict() for r in self.restrictions],
            "loss_of_benefits": [x.to_dict() for x in self.loss_of_benefits],
            "sanctions": [s.to_dict() for s in self.sanctions],
            "beneficiaries": [b.to_dict() for b in self.beneficiaries],
            "queried": self.queried,
        }


@dataclass
class KnowledgeGraph:
    """Connaissance organisée — entrée du Renderer et du futur rédacteur SLM."""

    question: str
    domains: List[LegalDomain] = field(default_factory=list)
    facts: LegalFacts = field(default_factory=LegalFacts)
    articles: List[Dict[str, Any]] = field(default_factory=list)
    sources: List[str] = field(default_factory=list)
    collections_queried: List[str] = field(default_factory=list)
    project: Optional[ProjectContext] = None
    domain_views: List[DomainKnowledge] = field(default_factory=list)
    merged_advantages: List[LegalFactEntry] = field(default_factory=list)
    regulatory_obligations: List[LegalFactEntry] = field(default_factory=list)
    cross_links: List[CrossReference] = field(default_factory=list)
    timeline: List[LegalEvent] = field(default_factory=list)
    conflicts: List[Conflict] = field(default_factory=list)
    executive_summary: List[str] = field(default_factory=list)
    conclusion: List[str] = field(default_factory=list)
    coverage: Optional[CoverageReport] = None
    recommendations: List[str] = field(default_factory=list)
    unanswered: List[str] = field(default_factory=list)
    next_steps: List[str] = field(default_factory=list)
    risk_points: List[str] = field(default_factory=list)
    person_profile: List[str] = field(default_factory=list)
    has_exploitable_content: bool = False
    short_answer: List[str] = field(default_factory=list)
    article_blocks: List[ArticleBlock] = field(default_factory=list)
    advantage_tiers: List[AdvantageTier] = field(default_factory=list)
    cumul_conditions: List[CumulCondition] = field(default_factory=list)
    legal_conflicts: List[LegalConflictDetail] = field(default_factory=list)
    legal_confidence: Optional[LegalConfidence] = None
    unified_conditions: List[str] = field(default_factory=list)
    ancillary_obligations: List[LegalFactEntry] = field(default_factory=list)
    business_synthesis: Optional[BusinessSynthesis] = None
    legal_reasoning: Optional[LegalReasoning] = None
    legal_profile: Optional[LegalProfile] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "question": self.question,
            "domains": list(self.domains),
            "facts": self.facts.to_dict() if hasattr(self.facts, "to_dict") else {},
            "sources": list(self.sources),
            "collections_queried": list(self.collections_queried),
            "project": self.project.to_dict() if self.project else None,
            "person_profile": list(self.person_profile),
            "domain_views": [v.to_dict() for v in self.domain_views],
            "merged_advantages": [a.to_dict() for a in self.merged_advantages],
            "regulatory_obligations": [o.to_dict() for o in self.regulatory_obligations],
            "cross_links": [x.to_dict() for x in self.cross_links],
            "timeline": [e.to_dict() for e in self.timeline],
            "conflicts": [c.to_dict() for c in self.conflicts],
            "executive_summary": list(self.executive_summary),
            "conclusion": list(self.conclusion),
            "coverage": self.coverage.to_dict() if self.coverage else None,
            "recommendations": list(self.recommendations),
            "unanswered": list(self.unanswered),
            "next_steps": list(self.next_steps),
            "risk_points": list(self.risk_points),
            "has_exploitable_content": self.has_exploitable_content,
            "articles_count": len(self.articles),
            "short_answer": list(self.short_answer),
            "article_blocks": [b.to_dict() for b in self.article_blocks],
            "advantage_tiers": [t.to_dict() for t in self.advantage_tiers],
            "cumul_conditions": [c.to_dict() for c in self.cumul_conditions],
            "legal_conflicts": [c.to_dict() for c in self.legal_conflicts],
            "legal_confidence": self.legal_confidence.to_dict() if self.legal_confidence else None,
            "unified_conditions": list(self.unified_conditions),
            "ancillary_obligations": [o.to_dict() for o in self.ancillary_obligations],
            "business_synthesis": self.business_synthesis.to_dict() if self.business_synthesis else None,
            "legal_reasoning": self.legal_reasoning.to_dict() if self.legal_reasoning else None,
            "legal_profile": self.legal_profile.to_dict() if self.legal_profile else None,
        }
