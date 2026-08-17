"""Investment Compatibility Engine — analyse géographique pour projets d'investissement.

Ce module est totalement indépendant du moteur juridique (Query_assistant).
Il enrichit le contexte envoyé au LLM sans modifier le pipeline RAG existant.
"""

from investment_engine.orchestrator import answer_with_investment_context
from investment_engine.models import CompatibilityReport, InvestmentAnalysis
from investment_engine.question_classifier import classify_question
from investment_engine.tag_classifier import extract_domain_tags

__all__ = [
    "answer_with_investment_context",
    "CompatibilityReport",
    "InvestmentAnalysis",
    "classify_question",
    "extract_domain_tags",
]
