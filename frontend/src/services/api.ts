import axios from 'axios';

const API_BASE_URL = import.meta.env.VITE_API_URL || '';
export const TOKEN_STORAGE_KEY = 'vermeg_auth_token';

// -----------------------------------------------------------------------------
// Interfaces RAG, Documents & Bibliothèque
// -----------------------------------------------------------------------------

export interface ClarificationQuestion {
  field_id: string;
  prompt: string;
  options: string[];
}

export interface QueryRequest {
  question: string;
  years?: number[];
  context?: Record<string, string>;
  use_llm?: boolean;
}

export interface ClarificationSubmitRequest {
  question: string;
  field_id: string;
  chosen_option: string;
  years?: number[];
  use_llm?: boolean;
  context?: Record<string, string>;
}

export interface QueryResponse {
  answer: string;
  domains: string[];
  sources: string[];
  question_type?: string;
  project_type?: string;
  geographic_zone?: string;
  execution_time_ms: number;
  need_clarification: boolean;
  clarification_question?: ClarificationQuestion;
  metadata?: Record<string, any>;
}

export interface HealthResponse {
  status: string;
  qdrant_connected: boolean;
  collections_count: number;
  collections: string[];
  ollama_model: string;
  device: string;
  api_online?: boolean;
  ministral_available?: boolean;
  rag_engine_ready?: boolean;
}

export interface LegalDomain {
  id: string;
  name: string;
  description: string;
  icon: string;
  document_count: number;
  tags: string[];
}

export interface LegalArticle {
  id: string;
  document_id: string;
  document_title: string;
  article_number: string;
  article_label: string;
  title?: string;
  content: string;
  legal_domain?: string;
  legal_topic?: string;
  year?: number;
  tags: string[];
  references: string[];
}

export interface LegalDocument {
  id: string;
  domain_id: string;
  domain_name: string;
  title: string;
  short_title: string;
  year?: number;
  document_type: string;
  official_reference?: string;
  date?: string;
  article_count: number;
  description?: string;
  source_file?: string;
  articles?: LegalArticle[];
}

export interface AdminCollectionInfo {
  name: string;
  points_count: number;
  vectors_count?: number;
  status: string;
  domain?: string;
}

export interface AdminLogEntry {
  id: string;
  timestamp: string;
  method: string;
  path: string;
  status_code: number;
  duration_ms: number;
  client_ip?: string;
}

export interface AdminStatsResponse {
  total_documents: number;
  total_articles: number;
  total_queries: number;
  active_collections: number;
  avg_latency_ms: number;
  success_rate_percent?: number;
  queries_by_domain?: Record<string, number>;
  queries_by_method?: Record<string, number>;
  users_by_role?: Record<string, number>;
  users_by_provider?: Record<string, number>;
  pipeline_breakdown_ms?: Record<string, number>;
  top_topics?: Array<{ topic: string; count: number; category: string; pct: number }>;
}

// -----------------------------------------------------------------------------
// Interfaces Authentification & Utilisateur SQLite
// -----------------------------------------------------------------------------

export interface UserPreferences {
  theme: 'dark' | 'light' | 'system';
  language: 'fr' | 'ar' | 'en';
  emailNotifications: boolean;
  defaultUseLlm: boolean;
}

export interface UserProfile {
  id: string;
  name: string;
  email: string;
  role: 'user' | 'admin' | 'juriste';
  created_at: string;
  avatar_url?: string;
  preferences: UserPreferences;
  is_online?: boolean;
  last_seen_at?: string;
}

export interface RegisterRequest {
  name: string;
  email: string;
  password: string;
  preferences?: Partial<UserPreferences>;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface AuthResponse {
  token: string;
  user: UserProfile;
  message: string;
}

export interface UpdateProfileRequest {
  name?: string;
  avatar_url?: string;
  preferences?: Partial<UserPreferences>;
}

export interface OAuthConfig {
  google_client_id?: string | null;
  microsoft_client_id?: string | null;
  is_google_configured: boolean;
  is_microsoft_configured: boolean;
}

export interface OAuthLoginPayload {
  token?: string;
  code?: string;
  redirect_uri?: string;
  code_verifier?: string;
}

// -----------------------------------------------------------------------------
// Diagnostic Pipeline Verbose (investissement_assistant.py --verbose)
// -----------------------------------------------------------------------------

export interface VerbosePipelineRequest {
  question: string;
  years?: number[];
  use_llm?: boolean;
  context?: Record<string, string>;
}

export interface VerbosePipelineResponse {
  question: string;
  answer: string;
  raw_terminal_trace: string;
  analysis_json: Record<string, any>;
  extracted_info: Record<string, any>;
  control_plane_info: Record<string, any>;
  chunks_count: number;
  chunks: Array<Record<string, any>>;
  facts_count: number;
  facts: Array<Record<string, any>>;
  sources: Array<Record<string, any>>;
  execution_time_ms: number;
  success: boolean;
}

// -----------------------------------------------------------------------------
// Client Axios avec Injection Automatique du Jeton de Session
// -----------------------------------------------------------------------------

const apiClient = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
  timeout: 300000,
});

apiClient.interceptors.request.use((config) => {
  try {
    const token = localStorage.getItem(TOKEN_STORAGE_KEY);
    if (token && config.headers) {
      config.headers.Authorization = `Bearer ${token}`;
      config.headers['X-Session-Token'] = token;
    }
  } catch {
    // Ignore localStorage access errors
  }
  return config;
});

// -----------------------------------------------------------------------------
// Service API Exporté
// -----------------------------------------------------------------------------

export const apiService = {
  // --- Authentification & Utilisateurs (SQLite Backend) ---

  async register(req: RegisterRequest): Promise<AuthResponse> {
    const response = await apiClient.post<AuthResponse>('/api/auth/register', req);
    if (response.data.token) {
      localStorage.setItem(TOKEN_STORAGE_KEY, response.data.token);
    }
    return response.data;
  },

  async login(req: LoginRequest): Promise<AuthResponse> {
    const response = await apiClient.post<AuthResponse>('/api/auth/login', req);
    if (response.data.token) {
      localStorage.setItem(TOKEN_STORAGE_KEY, response.data.token);
    }
    return response.data;
  },

  async getOAuthConfig(): Promise<OAuthConfig> {
    const response = await apiClient.get<OAuthConfig>('/api/auth/oauth/config');
    return response.data;
  },

  async loginOAuth(provider: 'google' | 'microsoft', payload: OAuthLoginPayload): Promise<AuthResponse> {
    const response = await apiClient.post<AuthResponse>(`/api/auth/oauth/${provider}`, payload);
    if (response.data.token) {
      localStorage.setItem(TOKEN_STORAGE_KEY, response.data.token);
    }
    return response.data;
  },

  async getMe(): Promise<UserProfile> {
    const response = await apiClient.get<UserProfile>('/api/auth/me');
    return response.data;
  },

  async updateProfile(req: UpdateProfileRequest): Promise<UserProfile> {
    const response = await apiClient.put<UserProfile>('/api/auth/profile', req);
    return response.data;
  },

  async logout(): Promise<void> {
    try {
      await apiClient.post('/api/auth/logout');
    } catch {
      // Ignorer si le serveur est indisponible
    } finally {
      localStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  },

  async getAdminUsers(): Promise<UserProfile[]> {
    const response = await apiClient.get<UserProfile[]>('/api/admin/users');
    return response.data;
  },

  // --- Système & Suggestions ---

  async getHealth(): Promise<HealthResponse> {
    const response = await apiClient.get<HealthResponse>('/api/health');
    return response.data;
  },

  async getSuggestions(): Promise<string[]> {
    const response = await apiClient.get<string[]>('/api/suggestions');
    return response.data;
  },

  async submitQuery(req: QueryRequest): Promise<QueryResponse> {
    const response = await apiClient.post<QueryResponse>('/api/query', req);
    return response.data;
  },

  async submitClarification(req: ClarificationSubmitRequest): Promise<QueryResponse> {
    const response = await apiClient.post<QueryResponse>('/api/clarify', req);
    return response.data;
  },

  // --- Bibliothèque & Documents ---

  async getDomains(): Promise<LegalDomain[]> {
    const response = await apiClient.get<LegalDomain[]>('/api/domains');
    return response.data;
  },

  async getDocuments(domain?: string, year?: number): Promise<LegalDocument[]> {
    const params: Record<string, any> = {};
    if (domain) params.domain = domain;
    if (year) params.year = year;
    const response = await apiClient.get<LegalDocument[]>('/api/documents', { params });
    return response.data;
  },

  async getDocumentById(documentId: string): Promise<LegalDocument> {
    const response = await apiClient.get<LegalDocument>(`/api/documents/${documentId}`);
    return response.data;
  },

  getDocumentPdfUrl(documentId: string): string {
    return `${API_BASE_URL}/api/documents/${documentId}/pdf`;
  },

  async getDocumentPdfBuffer(documentId: string): Promise<ArrayBuffer> {
    const response = await apiClient.get<ArrayBuffer>(`/api/documents/${documentId}/pdf`, {
      responseType: 'arraybuffer',
    });
    return response.data;
  },

  getDocumentDownloadUrl(documentId: string): string {
    return `${API_BASE_URL}/api/documents/${documentId}/download`;
  },

  async getArticleById(articleId: string): Promise<LegalArticle> {
    const response = await apiClient.get<LegalArticle>(`/api/articles/${articleId}`);
    return response.data;
  },

  // --- Supervision Administrateur ---

  async getAdminCollections(): Promise<AdminCollectionInfo[]> {
    const response = await apiClient.get<AdminCollectionInfo[]>('/api/admin/collections');
    return response.data;
  },

  async getAdminLogs(): Promise<AdminLogEntry[]> {
    const response = await apiClient.get<AdminLogEntry[]>('/api/admin/logs');
    return response.data;
  },

  async getAdminStats(): Promise<AdminStatsResponse> {
    const response = await apiClient.get<AdminStatsResponse>('/api/admin/stats');
    return response.data;
  },

  // --- Diagnostic & Mode Verbose (CLI inspecteur) ---

  async runVerbosePipeline(req: VerbosePipelineRequest): Promise<VerbosePipelineResponse> {
    const response = await apiClient.post<VerbosePipelineResponse>('/api/diagnostics/verbose-query', req);
    return response.data;
  },
};
