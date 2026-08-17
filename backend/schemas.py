"""Schémas Pydantic pour l'API RAG Juridique & Investissement."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ClarificationOption(BaseModel):
    id: str
    label: str


class ClarificationQuestionSchema(BaseModel):
    field_id: str
    prompt: str
    options: List[str] = Field(default_factory=list)


class ClarificationSubmitRequest(BaseModel):
    question: str
    field_id: str
    chosen_option: str
    years: Optional[List[int]] = None
    use_llm: bool = True
    context: Optional[Dict[str, str]] = None


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=2, description="Question en langage naturel de l'utilisateur")
    years: Optional[List[int]] = Field(default=None, description="Années fiscales ciblées (optionnel)")
    context: Optional[Dict[str, str]] = Field(default=None, description="Réponses aux questions de clarification")
    use_llm: bool = Field(default=True, description="Appeler le modèle LLM / SLM pour générer la réponse textuelle")


class QueryResponse(BaseModel):
    answer: str
    domains: List[str] = Field(default_factory=list)
    sources: List[str] = Field(default_factory=list)
    question_type: Optional[str] = None
    project_type: Optional[str] = None
    geographic_zone: Optional[str] = None
    execution_time_ms: float = 0.0
    need_clarification: bool = False
    clarification_question: Optional[ClarificationQuestionSchema] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class HealthResponse(BaseModel):
    status: str
    qdrant_connected: bool
    collections_count: int
    collections: List[str]
    ollama_model: str
    device: str
    api_online: bool = True
    ministral_available: bool = True
    rag_engine_ready: bool = True


class LegalDomain(BaseModel):
    id: str
    name: str
    description: str
    icon: str
    document_count: int
    tags: List[str] = Field(default_factory=list)


class LegalArticle(BaseModel):
    id: str
    document_id: str
    document_title: str
    article_number: str
    article_label: str
    title: Optional[str] = None
    content: str
    legal_domain: Optional[str] = None
    legal_topic: Optional[str] = None
    year: Optional[int] = None
    tags: List[str] = Field(default_factory=list)
    references: List[str] = Field(default_factory=list)


class LegalDocument(BaseModel):
    id: str
    domain_id: str
    domain_name: str
    title: str
    short_title: str
    year: Optional[int] = None
    document_type: str
    official_reference: Optional[str] = None
    date: Optional[str] = None
    article_count: int = 0
    description: Optional[str] = None
    source_file: Optional[str] = None
    articles: Optional[List[LegalArticle]] = None


class AdminCollectionInfo(BaseModel):
    name: str
    points_count: int = 0
    vectors_count: Optional[int] = None
    status: str = "green"
    domain: Optional[str] = None


class AdminLogEntry(BaseModel):
    id: str
    timestamp: str
    method: str
    path: str
    status_code: int
    duration_ms: float
    client_ip: Optional[str] = None


class AdminStatsResponse(BaseModel):
    total_documents: int
    total_articles: int
    total_queries: int
    active_collections: int
    avg_latency_ms: float
    success_rate_percent: float = 99.2
    queries_by_domain: Dict[str, int] = Field(default_factory=dict)
    queries_by_method: Dict[str, int] = Field(default_factory=dict)
    users_by_role: Dict[str, int] = Field(default_factory=dict)
    users_by_provider: Dict[str, int] = Field(default_factory=dict)
    pipeline_breakdown_ms: Dict[str, float] = Field(default_factory=dict)
    top_topics: List[Dict[str, Any]] = Field(default_factory=list)


# -----------------------------------------------------------------------------
# Schémas Utilisateurs & Authentification SQLite
# -----------------------------------------------------------------------------


class UserPreferencesSchema(BaseModel):
    theme: str = "dark"
    language: str = "fr"
    emailNotifications: bool = True
    defaultUseLlm: bool = True


class UserProfileResponse(BaseModel):
    id: str
    name: str
    email: str
    role: str
    created_at: str
    avatar_url: Optional[str] = None
    preferences: UserPreferencesSchema
    is_online: bool = False
    last_seen_at: Optional[str] = None


class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, description="Nom complet ou prénom de l'utilisateur")
    email: str = Field(..., min_length=5, description="Adresse email valide")
    password: str = Field(..., min_length=4, description="Mot de passe sécurisé")
    preferences: Optional[Dict[str, Any]] = None


class LoginRequest(BaseModel):
    email: str = Field(..., description="Adresse email de l'utilisateur")
    password: str = Field(..., description="Mot de passe")


class AuthResponse(BaseModel):
    token: str
    user: UserProfileResponse
    message: str = "Authentification réussie"


class UpdateProfileRequest(BaseModel):
    name: Optional[str] = None
    avatar_url: Optional[str] = None
    preferences: Optional[Dict[str, Any]] = None


class OAuthLoginRequest(BaseModel):
    token: Optional[str] = Field(None, description="Jeton ID token ou Access token OAuth")
    code: Optional[str] = Field(None, description="Code d'autorisation OAuth 2.0")
    redirect_uri: Optional[str] = Field(None, description="URI de redirection utilisée lors de l'autorisation")
    code_verifier: Optional[str] = Field(None, description="Code verifier PKCE (optionnel)")


class OAuthConfigResponse(BaseModel):
    google_client_id: Optional[str] = None
    microsoft_client_id: Optional[str] = None
    microsoft_tenant_id: Optional[str] = "common"
    is_google_configured: bool = False
    is_microsoft_configured: bool = False


# -----------------------------------------------------------------------------
# Schémas Diagnostic & Inspection Verbose du Pipeline
# -----------------------------------------------------------------------------


class VerbosePipelineRequest(BaseModel):
    question: str = Field(..., min_length=1, description="Question juridique ou d'investissement à diagnostiquer")
    years: Optional[List[int]] = Field(None, description="Années des lois de finances ciblées (ex: [2024, 2026])")
    use_llm: bool = Field(True, description="Activer ou désactiver la génération Ministral 8B")
    context: Optional[Dict[str, str]] = Field(None, description="Contexte de clarification préalable")


class VerbosePipelineResponse(BaseModel):
    question: str
    answer: str
    raw_terminal_trace: str
    analysis_json: Dict[str, Any]
    extracted_info: Dict[str, Any]
    control_plane_info: Dict[str, Any]
    chunks_count: int
    chunks: List[Dict[str, Any]] = []
    facts_count: int
    facts: List[Dict[str, Any]] = []
    sources: List[Dict[str, Any]] = []
    execution_time_ms: float
    success: bool = True


