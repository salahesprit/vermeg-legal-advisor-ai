#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
query_assistant.py
===================
Moteur de reponse pour l'assistant juridique "Lois de finances tunisiennes".

--------------------------------------------------------------------------
CHANGEMENTS ISSUS DE LA REVUE TECHNIQUE :
--------------------------------------------------------------------------
[HYBRID-1] La recherche n'est plus "dense + boost tag manuel" mais une
    vraie fusion RRF (Reciprocal Rank Fusion) native Qdrant entre :
      - un vecteur DENSE (bge-m3), qui capture le sens ;
      - un vecteur SPARSE BM25 (fastembed), qui capture le match lexical
        exact (numeros d'article, sigles, montants, termes juridiques
        precis) que le dense seul rate souvent.
    RRF fusionne les DEUX classements par RANG (pas par score brut, qui
    n'est pas comparable entre dense et sparse) -> plus robuste qu'une
    ponderation arbitraire.

[HYBRID-2] Les TAGS servent de FILTRE QDRANT SOFT (tag principal uniquement,
    avec fallback non filtre si vide). Le classement final vient du reranker.

[HYBRID-3] RERANKER : les ~30 candidats obtenus par RRF sont repasses
    dans un cross-encoder (BAAI/bge-reranker-v2-m3) qui score
    precisement chaque paire (question, chunk). C'est cette etape qui a
    le plus d'impact sur la precision finale -> le retrieval (RRF) doit
    avoir du RAPPEL large, le reranker fait la PRECISION.

[HYBRID-4] group_by_article() et build_comparison_view() sont
    INCHANGES : le regroupement par article et la comparaison inter-
    annees restent une bonne pratique et n'avaient pas besoin d'etre
    revus.

Dependances additionnelles requises :
    pip install fastembed

Usage:
    python query_assistant.py "Un tunisien resident a l'etranger peut-il importer une voiture ?"
    python query_assistant.py "Differences PME entre 2025 et 2026"
    python query_assistant.py "..." --years 2025 2026 --no-llm
"""

import os
import re
import sys
import io
import time
import argparse
from threading import Lock
from typing import List, Dict, Optional, Tuple, Any
from collections import defaultdict

# Force UTF-8 sur stdout/stderr pour éviter UnicodeEncodeError sur Windows (cp1252)
if hasattr(sys.stdout, "buffer"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "buffer"):
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

import torch
from qdrant_client import QdrantClient
from qdrant_client.http import models as qm
from sentence_transformers import SentenceTransformer
from transformers import AutoTokenizer, AutoModelForSequenceClassification
from fastembed import SparseTextEmbedding

from torch_device import device_summary, move_batch_to_device, resolve_torch_device

from rag_context import (
    detect_question_type,
    filter_articles_by_relevance,
    apply_type_limits,
    build_adaptive_prompt,
    theme_matches,
    _tag_keywords,
    extract_focused_text,
    TYPE_LIMITS,
    QUESTION_TYPE_FACTUAL,
)
from tag_utils import (
    detect_tags_in_query,
    expand_query,
    resolve_filter_tag_values,
    TAG_EXPANSIONS,
)
from knowledge.retrieval_scoring import (
    INVESTMENT_COLLECTIONS,
    EXCHANGE_COLLECTIONS,
    COMPANY_COLLECTIONS,
    RetrievalContext,
    decompose_retrieval_query,
    embedding_query_from_context,
    filter_and_score_candidates,
    rerank_query_from_context,
)
from investment_engine.query_extraction import is_exchange_question

from Ingest_qdrant import (
    COLLECTION_PREFIX,
    EMBEDDING_MODEL_NAME,
    SPARSE_MODEL_NAME,
    DENSE_VECTOR_NAME,
    SPARSE_VECTOR_NAME,
)

# Mode debug : rapport diagnostic complet en fin de pipeline (aucun impact si DEBUG=False).
DEBUG = False

DEBUG_SECTION_WIDTH = 52
DEBUG_CHUNK_PREVIEW_CHARS = 500

QDRANT_HOST = os.environ.get("QDRANT_HOST", "localhost")
QDRANT_PORT = int(os.environ.get("QDRANT_PORT", 6333))

RERANKER_MODEL_NAME = "BAAI/bge-reranker-v2-m3"

# Passage reranker (A/B test) — FULL = comportement historique inchangé.
from knowledge.rerank_passage import (  # noqa: E402
    RERANK_PASSAGE_MODE,
    RerankPassageMode,
    build_rerank_passage,
)

# LLM local (Ollama) utilise si aucune cle ANTHROPIC_API_KEY n'est
# definie. Modifiable via la variable d'environnement OLLAMA_MODEL.
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "coreworxlab/caal-ministral:latest")

# Pipeline retrieval standard : Dense 50 + BM25 50 -> RRF -> Top 30 -> Rerank -> Top 5
DENSE_TOP_K = 50
BM25_TOP_K = 50
RRF_K = 60
RRF_TOP_K = 30
RERANK_OUTPUT_TOP_K = 10

# Pipeline COMPARAISON (par annee) : Dense 50 + BM25 50 -> RRF Top 20 -> Rerank -> Top 5 / annee
COMPARISON_RRF_TOP_K = 20
COMPARISON_PER_YEAR_TOP = 10

# Nombre final d'articles envoyes au SLM. 8 articles x 4000 chars = contexte
# ingérable pour Ministral 8B -> melange de sujets. On vise peu mais precis.
FINAL_TOP_K = 10
FINAL_TOP_K_COMPARISON = 10
PER_YEAR_TOP_K = 10

# Seuil minimal du reranker : en dessous, le chunk est probablement hors-sujet.
# Calibré à 0.05 pour BGE-Reranker-v2-m3 sur textes juridiques avec fallback Top-K.
RERANK_MIN_SCORE = 0.05
# Comparaisons : la question "differences entre X et Y" score bas sur chaque
# passage pris isolement -> seuil plus bas + requete thematique au reranker.
RERANK_MIN_SCORE_COMPARISON = 0.05

# Limite de caracteres de texte article dans le prompt (SLM = fenetre courte).
MAX_PROMPT_ARTICLE_CHARS = 2200

MAX_TAGS = 3

YEAR_RE = re.compile(r"\b(20\d{2})\b")
COMPARISON_RE = re.compile(
    r"diff[ée]rence|compar(?:er|ez|ons|aison|[ée]e?s?)|[ée]volution|changement|qu['']est.ce qui a chang[ée]|modifi[ée]?s?\b"
    r"|versus|\bvs\.?\b|entre.+\bet",
    re.IGNORECASE,
)


# ----------------------------------------------------------------------------
# 1) DETECTION D'INTENTION
# ----------------------------------------------------------------------------
def _count_by_collection(chunks: List[Dict]) -> Dict[str, int]:
    counts: Dict[str, int] = defaultdict(int)
    for chunk in chunks or []:
        coll = str(chunk.get("collection") or "unknown")
        counts[coll] += 1
    return dict(sorted(counts.items()))


def _append_existing_collections(
    client: QdrantClient,
    names: List[str],
    target: List[str],
) -> List[str]:
    for name in names:
        if name in target:
            continue
        try:
            if client.collection_exists(name):
                target.append(name)
        except Exception:
            pass
    return target


def _extract_fiscal_years(question: str) -> List[int]:
    """Années LF explicites — exclut les numéros de loi/décret (ex. 2016-71, 2017-389)."""
    q = question or ""
    all_years = sorted({int(y) for y in YEAR_RE.findall(q)})
    law_number_years = {int(m.group(1)) for m in re.finditer(r"\b(20\d{2})-\d+\b", q)}
    fiscal_explicit = {
        int(y) for y in re.findall(r"loi(?:s)? de finances?\s*(20\d{2})", q, re.I)
    }
    fiscal_explicit |= {int(y) for y in re.findall(r"\blf\s*(20\d{2})\b", q, re.I)}
    fiscal_explicit |= {
        int(y) for y in re.findall(r"finances?\s+(20\d{2})", q, re.I)
    }
    out: List[int] = []
    for y in all_years:
        if y in law_number_years and y not in fiscal_explicit:
            continue
        out.append(y)
    return out


def detect_intent(question: str, *, response_intent=None) -> Dict:
    years_found = _extract_fiscal_years(question)
    from knowledge.cumulative_benefits import is_cumulative_benefits_question

    is_cumulative = is_cumulative_benefits_question(question)
    is_comparison = (
        not is_cumulative
        and (bool(COMPARISON_RE.search(question)) or len(years_found) >= 2)
    )
    tags_found = detect_tags_in_query(question, max_tags=MAX_TAGS)

    from investment_engine.domain_detection import detect_legal_domain

    domain = detect_legal_domain(question)
    intent = {
        "years": years_found,
        "is_comparison": is_comparison,
        "is_cumulative_benefits": is_cumulative,
        "tags": tags_found,
        "legal_domain": domain,
        "is_exchange": domain == "exchange",
    }
    intent["question_type"] = detect_question_type(question, intent)
    from knowledge.multi_query_retrieval import is_tre_general_question

    intent["is_tre_general"] = is_tre_general_question(question)
    from knowledge.person_type_extraction import extract_person_context

    person_ctx = extract_person_context(question)
    intent["person_type"] = person_ctx.person_type
    intent["person_intent"] = person_ctx.intent
    intent["person_context"] = person_ctx.to_dict()
    if person_ctx.person_type == "resident_tunisia":
        intent["is_tre_general"] = False
    if intent["is_exchange"]:
        from knowledge.exchange_topics import detect_question_topic

        intent["exchange_topic"] = detect_question_topic(question)
        intent["exchange_facet"] = {"id": intent["exchange_topic"]}

    from investment_engine.query_extraction import extract_investment_query
    from investment_engine.response_intent import apply_response_intent

    extraction = extract_investment_query(question)
    intent["pipeline_mode"] = extraction.mode
    if response_intent is not None:
        intent = apply_response_intent(intent, response_intent)
    return intent


def rerank_query_for_intent(question: str, intent: Dict) -> str:
    """Single CrossEncoder query-routing entry.

    Ownership (P15/P16 — do not move without identical-behaviour proof):

    * **Context-owned (A):** TVA, PME fiscal, ZDR, export, project — prepared in
      ``decompose_retrieval_query`` → ``ctx.rerank_query``. When specialized,
      this function **reuses** that string unchanged (no second helper call).
    * **Router-owned (B), intentional:** exchange topic, incentive-loss EXTRA,
      comparison ``TAG_EXPANSIONS`` — generated here only (not in RetrievalContext).

    PME gates (intentional asymmetry — not merged in P16):
      decompose prepares EXTRA under ``is_pme_fiscal_question``;
      this fallback uses ``is_pme_beneficiary_question`` when context has no
      specialized rewrite (broader; includes non-fiscal PME).
    """
    ctx_dict = intent.get("_retrieval_context") or {}
    prepared = (ctx_dict.get("rerank_query") or "").strip()
    ctx_base = (ctx_dict.get("original_question") or "").strip()
    # Specialized rewrite already in context → CE consumes it as-is (P14).
    if prepared and (
        ctx_dict.get("has_project")
        or (ctx_base and prepared.casefold() != ctx_base.casefold())
    ):
        return prepared

    if intent.get("is_exchange"):
        from knowledge.exchange_topics import exchange_rerank_query
        return exchange_rerank_query(question, intent)

    from knowledge.regional_development_retrieval import (
        is_regional_development_question,
        regional_development_rerank_query,
    )

    if is_regional_development_question(question):
        return regional_development_rerank_query(question)

    from knowledge.export_incentives_retrieval import (
        export_incentives_rerank_query,
        is_export_incentives_question,
    )

    if is_export_incentives_question(question):
        return export_incentives_rerank_query(question)

    from knowledge.tva_retrieval import is_tva_question, tva_rerank_query

    if is_tva_question(question) or re.search(r"taux\s+r[ée]duit", question or "", re.I):
        return tva_rerank_query(question)

    if intent.get("_retrieval_context", {}).get("has_project"):
        return rerank_query_from_context(question, intent)

    if intent.get("is_comparison") and intent.get("tags"):
        for tag in intent["tags"]:
            expansion = TAG_EXPANSIONS.get(tag)
            if expansion:
                return expansion

    from knowledge.pme_retrieval import is_pme_beneficiary_question, pme_rerank_query

    # Fallback only: context-owned PME fiscal already returned above.
    # Broader gate than decompose's is_pme_fiscal_question (intentional).
    if is_pme_beneficiary_question(question):
        return pme_rerank_query(question)

    from knowledge.incentive_loss_retrieval import (
        incentive_loss_rerank_query,
        is_incentive_loss_question,
    )

    if is_incentive_loss_question(question):
        return incentive_loss_rerank_query(question)

    return question


def rerank_min_score_for_intent(intent: Dict) -> float:
    if intent.get("is_comparison"):
        return RERANK_MIN_SCORE_COMPARISON
    return RERANK_MIN_SCORE


# ----------------------------------------------------------------------------
# DEBUG — rapport unifie (aucun impact sur le pipeline si DEBUG=False)
# ----------------------------------------------------------------------------
def _debug_preview(text: Optional[str], n: int = DEBUG_CHUNK_PREVIEW_CHARS) -> str:
    text = (text or "").strip()
    if len(text) <= n:
        return text
    return text[:n] + "..."


def _debug_document(payload: Dict) -> str:
    return payload.get("source_file") or payload.get("title") or "n/a"


def _debug_page(payload: Dict) -> str:
    page = payload.get("page") or payload.get("page_number")
    return str(page) if page is not None else "n/a"


def _debug_law_document(payload: Dict) -> str:
    if payload.get("title"):
        return payload["title"]
    year = payload.get("fiscal_year")
    if year:
        return f"Loi de finances {year}"
    return payload.get("source_file") or "n/a"


def _format_score_4(value: Optional[float]) -> str:
    if value is None:
        return "n/a"
    return f"{float(value):.4f}"


def _debug_section(title: str) -> None:
    w = DEBUG_SECTION_WIDTH
    print("\n" + "=" * w)
    print(title)
    print("=" * w)


def _debug_separator() -> None:
    print("-" * DEBUG_SECTION_WIDTH)


def _estimate_tokens(text: str) -> int:
    """Estimation grossiere (~4 caracteres par token)."""
    return max(1, len(text or "") // 4)


def _init_debug_state(intent: Dict) -> Dict[str, Any]:
    return intent.setdefault("_debug", {
        "retrieved_count": 0,
        "reranked_count": 0,
        "retrieval_time_ms": 0.0,
        "rerank_time_ms": 0.0,
        "generation_time_ms": 0.0,
        "top5_before_rerank": [],
        "top5_after_rerank": [],
    })


def _llm_text_for_chunk(article: Dict, intent: Dict) -> str:
    qtype = intent.get("question_type", QUESTION_TYPE_FACTUAL)
    max_chars = TYPE_LIMITS.get(qtype, TYPE_LIMITS[QUESTION_TYPE_FACTUAL])["max_chars"]
    intent_copy = dict(intent)
    intent_copy["_question"] = intent.get("_question", "")
    return extract_focused_text(article, intent_copy, max_chars)


def _print_debug_chunk(
    rank: int,
    chunk: Dict,
    *,
    show_reranker: bool = False,
    preview_only: bool = True,
    llm_text: Optional[str] = None,
) -> None:
    print(f"\nRank {rank}")
    if show_reranker:
        print(f"Score reranker : {_format_score_4(chunk.get('rerank_score'))}")
    if chunk.get("final_score") is not None:
        print(f"Score final (RRF+bonus) : {_format_score_4(chunk.get('final_score'))}")
        if chunk.get("business_bonus"):
            print(f"Bonus metier : {_format_score_4(chunk.get('business_bonus'))}")
        if chunk.get("business_penalty"):
            print(f"Penalite bruit : {_format_score_4(chunk.get('business_penalty'))}")
    if not show_reranker or chunk.get("dense_score") is not None:
        print(f"Dense Score : {_format_score_4(chunk.get('dense_score'))}")
        print(f"BM25 Score : {_format_score_4(chunk.get('bm25_score'))}")
        print(f"RRF Score : {_format_score_4(chunk.get('rrf_score'))}")
    print(f"Document : {_debug_law_document(chunk)}")
    print(f"Annee : {chunk.get('fiscal_year', 'n/a')}")
    print(f"Article : {chunk.get('article_label', 'n/a')}")
    print(f"Chunk ID : {chunk.get('point_id', 'n/a')}")
    if llm_text is not None:
        print(f"Texte complet envoye au LLM :\n{llm_text}")
    else:
        label = "Texte" if preview_only else "Texte complet envoye au LLM"
        text = chunk.get("chunk_text") or ""
        if preview_only:
            text = _debug_preview(text)
        print(f"{label} : {text}")
    _debug_separator()


def print_debug_report(
    question: str,
    intent: Dict,
    articles_sent: List[Dict],
    prompt: str,
    llm_response: Optional[str],
    llm_model: str,
) -> None:
    """Affiche le rapport DEBUG complet dans l'ordre demande."""
    if not DEBUG:
        return

    dbg = intent.get("_debug", {})
    top5_before = dbg.get("top5_before_rerank") or []
    top5_after = dbg.get("top5_after_rerank") or []

    _debug_section("QUESTION")
    print(question)

    rctx = intent.get("_retrieval_context") or {}
    if intent.get("is_exchange"):
        _debug_section("DOMAINE CHANGES")
        print("Détection : question relative au droit des changes")
        print(f"Collections exchange : {', '.join(EXCHANGE_COLLECTIONS)}")
    if rctx.get("has_project"):
        _debug_section("RETRIEVAL METIER (gouvernorat exclu de l'embedding)")
        print(f"Type projet : {rctx.get('project_type')} ({rctx.get('project_label')})")
        print(f"Gouvernorat (coherence geo uniquement) : {rctx.get('governorate') or 'n/a'}")
        print(f"Requete embedding : {rctx.get('embedding_query')}")
        print(f"Mots-cles : {', '.join(rctx.get('retrieval_keywords') or [])}")
        rejects = dbg.get("business_filter_rejects") or []
        if rejects:
            print(f"Chunks rejetes avant rerank : {len(rejects)}")
            for entry in rejects[:8]:
                print(f"  REJET {entry.get('article')} — {entry.get('reason')}")

    _debug_section("TOP 5 RETRIEVED CHUNKS (AVANT RERANKING)")
    if not top5_before:
        print("(aucun chunk)")
    else:
        for rank, chunk in enumerate(top5_before[:5], start=1):
            _print_debug_chunk(rank, chunk, show_reranker=False, preview_only=True)

    _debug_section("TOP 5 APRES RERANKING")
    if not top5_after:
        print("(aucun chunk)")
    else:
        for rank, chunk in enumerate(top5_after[:5], start=1):
            _print_debug_chunk(rank, chunk, show_reranker=True, preview_only=True)

    _debug_section("TOP 5 ENVOYES AU LLM")
    if not articles_sent:
        print("(aucun chunk)")
    else:
        intent_copy = dict(intent)
        intent_copy["_question"] = question
        for rank, article in enumerate(articles_sent, start=1):
            llm_text = _llm_text_for_chunk(article, intent_copy)
            print(f"\nRank {rank}")
            print(f"Score reranker : {_format_score_4(article.get('rerank_score'))}")
            print(f"Document : {_debug_law_document(article)}")
            print(f"Annee : {article.get('fiscal_year', 'n/a')}")
            print(f"Article : {article.get('article_label', 'n/a')}")
            print(f"Chunk ID : {article.get('point_id', 'n/a')}")
            print(f"Texte complet envoye au LLM :\n{llm_text}")
            _debug_separator()

    # investment_assistant : liste fusionnée juste avant le prompt
    if articles_sent and any(a.get("_display_label") for a in articles_sent):
        from investment_engine.llm_context import print_fused_chunks_for_llm
        print_fused_chunks_for_llm(articles_sent)

    _debug_section("PROMPT ENVOYE AU LLM")
    print(prompt)

    _debug_section("REPONSE DU LLM")
    if llm_response:
        print(llm_response)
    elif not intent.get("_use_llm", True):
        print("(appel LLM desactive — --no-llm)")
    else:
        print("(aucune reponse — LLM indisponible ou prompt renvoye tel quel)")

    context_tokens = _estimate_tokens(prompt)
    _debug_section("STATISTIQUES")
    collections_queried = dbg.get("collections_queried") or []
    if collections_queried:
        print(f"Collections interrogées : {', '.join(collections_queried)}")
    retrieved_by = dbg.get("retrieved_by_collection") or {}
    if retrieved_by:
        print("Chunks récupérés par collection :")
        for coll, count in retrieved_by.items():
            print(f"  {coll} : {count}")
    reranked_by = dbg.get("reranked_by_collection") or {}
    if reranked_by:
        print("Chunks rerankés par collection :")
        for coll, count in reranked_by.items():
            print(f"  {coll} : {count}")
    sent_by = _count_by_collection(articles_sent)
    if sent_by:
        print("Chunks envoyés au LLM par collection :")
        for coll, count in sent_by.items():
            print(f"  {coll} : {count}")
    print(f"Nombre de chunks recuperes : {dbg.get('retrieved_count', 0)}")
    print(f"Nombre de chunks rerankes : {dbg.get('reranked_count', 0)}")
    print(f"Nombre de tokens du contexte : {context_tokens}")
    print(f"Temps Retrieval : {dbg.get('retrieval_time_ms', 0.0):.0f} ms")
    print(f"Temps Reranking : {dbg.get('rerank_time_ms', 0.0):.0f} ms")
    print(f"Temps Generation : {dbg.get('generation_time_ms', 0.0):.0f} ms")
    print(f"Modele Embedding : {EMBEDDING_MODEL_NAME}")
    print(f"Modele Reranker : {RERANKER_MODEL_NAME}")
    print(f"Modele LLM : {llm_model}")


# ----------------------------------------------------------------------------
# 2) ENGINE (singleton)
# ----------------------------------------------------------------------------
class LegalAssistantEngine:
    _instance = None
    _lock = Lock()

    def __init__(self):
        self.device = resolve_torch_device()
        if DEBUG:
            print(f"[device] PyTorch utilise : {device_summary()}")

        self.client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT, check_compatibility=False)
        self.dense_model = SentenceTransformer(EMBEDDING_MODEL_NAME, device=self.device)
        self.sparse_model = SparseTextEmbedding(model_name=SPARSE_MODEL_NAME)

        # [FIX] Chargement DIRECT via transformers (AutoTokenizer +
        # AutoModelForSequenceClassification) au lieu du wrapper
        # sentence_transformers.CrossEncoder : certaines combinaisons
        # de versions recentes de sentence-transformers/transformers
        # font planter le chargement de bge-reranker-v2-m3 via
        # CrossEncoder (erreur "Unrecognized processing class", le
        # wrapper essaie de passer par AutoProcessor qui ne trouve pas
        # de config adaptee pour ce repo). Le chargement direct evite
        # ce chemin de code et fonctionne de maniere fiable.
        self.reranker_tokenizer = AutoTokenizer.from_pretrained(RERANKER_MODEL_NAME)
        self.reranker_model = AutoModelForSequenceClassification.from_pretrained(RERANKER_MODEL_NAME)
        self.reranker_model.to(self.device)
        self.reranker_model.eval()

        self._year_collections_cache: Optional[Dict[int, str]] = None

    @classmethod
    def get(cls) -> "LegalAssistantEngine":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def list_year_collections(self, refresh: bool = False) -> Dict[int, str]:
        if self._year_collections_cache is not None and not refresh:
            return self._year_collections_cache

        all_collections = self.client.get_collections().collections
        year_to_name = {}
        prefix = f"{COLLECTION_PREFIX}_"
        for c in all_collections:
            if not c.name.startswith(prefix):
                continue
            suffix = c.name[len(prefix):]
            if suffix.isdigit():
                year_to_name[int(suffix)] = c.name
        self._year_collections_cache = year_to_name
        return year_to_name

    def embed_dense(self, text: str) -> List[float]:
        return self.dense_model.encode(f"query: {text}", normalize_embeddings=True).tolist()

    def embed_sparse(self, text: str) -> qm.SparseVector:
        vec = next(self.sparse_model.embed([text]))
        return qm.SparseVector(indices=vec.indices.tolist(), values=vec.values.tolist())

    # ------------------------------------------------------------------
    # 3) RECHERCHE HYBRIDE (dense + BM25, fusion RRF native Qdrant)
    # ------------------------------------------------------------------
    def hybrid_search(self, question: str, intent: Dict) -> List[Dict]:
        """
        Strategie :
          - determine les collections/annees a interroger ;
          - construit un filtre Qdrant SOFT sur `tags` si des tags forts
            sont detectes (avec fallback non filtre si le filtre ne
            retourne rien) ;
          - embedde la question de recherche en dense ET en sparse (bm25) :
            sous plan authoritative, ``question`` (= derived_search_query) ;
            sinon ``embedding_query_from_context`` / ``expand_query`` ;
          - execute UNE requete Qdrant par collection avec `prefetch`
            (dense + sparse) et `query=FusionQuery(fusion=RRF)` : Qdrant
            fusionne les deux classements par rang, cote serveur ;
          - reranke les candidats fusionnes avec un cross-encoder
            (bge-reranker-v2-m3) sur la requete CE choisie par
            ``rerank_query_for_intent`` — preferant ``RetrievalContext.rerank_query``
            lorsqu'un rewrite specialise existe (TVA, PME, projet, …),
            sans re-enrichir ce rewrite ;
          - retourne les FINAL_TOP_K meilleurs apres reranking.
        """
        detected_tags = intent.get("tags") or []
        intent.setdefault("_original_question", question)
        precomputed = intent.get("_precomputed_retrieval_context")
        if isinstance(precomputed, dict) and precomputed.get("has_project"):
            retrieval_ctx = RetrievalContext.from_dict(precomputed)
            if not retrieval_ctx.original_question:
                retrieval_ctx.original_question = question
        else:
            retrieval_ctx = decompose_retrieval_query(question)
        intent["_retrieval_context"] = retrieval_ctx.to_dict()

        plan_authoritative = bool(intent.get("_retrieval_plan_authoritative"))
        fallback_expanded = (
            question if plan_authoritative else expand_query(question, detected_tags)
        )
        from knowledge.exchange_query_builder import (
            build_exchange_query,
            detect_exchange_theme,
            is_import_equipment_question,
            matches_exchange_profile,
        )
        from knowledge.multi_query_retrieval import (
            build_retrieval_sub_queries,
            is_tre_general_question,
            merge_multi_query_candidates,
            tre_general_dual_sub_queries,
        )

        if (
            not plan_authoritative
            and (
            intent.get("is_exchange")
            or intent.get("legal_domain") == "exchange"
            or matches_exchange_profile(question)
            )
        ):
            fallback_expanded = build_exchange_query(question)
            intent.setdefault("_debug", {})["exchange_query_theme"] = detect_exchange_theme(question)

        if plan_authoritative:
            sub_queries = list(intent.get("_planned_parallel_queries") or [question])
        else:
            sub_queries = build_retrieval_sub_queries(
                question,
                legal_domain=intent.get("legal_domain"),
            )
        use_multi_query = len(sub_queries) > 1

        # Planner SoT (P13/P14): when authoritative, do not restore
        # embedding_query_from_context — vectors use derived_search_query.
        expanded_question = (
            question
            if plan_authoritative
            else embedding_query_from_context(question, intent, fallback_expanded)
        )
        intent.setdefault("_debug", {})["embedding_query"] = expanded_question
        intent.setdefault("_debug", {})["multi_query"] = use_multi_query
        if use_multi_query:
            intent["_debug"]["sub_queries"] = sub_queries

        year_to_collection = self.list_year_collections()
        is_exchange = bool(intent.get("is_exchange"))
        years = intent.get("years") or []

        if years:
            collections_to_query = [
                year_to_collection[y] for y in years if y in year_to_collection
            ]
            missing = [y for y in years if y not in year_to_collection]
            for y in missing:
                print(f"Avertissement: aucune collection pour l'annee {y}.", file=sys.stderr)
        else:
            collections_to_query = list(year_to_collection.values())

        # Droit des changes : collections exchange uniquement (sauf comparaison LF explicite)
        if is_exchange:
            exchange_cols = _append_existing_collections(
                self.client,
                list(EXCHANGE_COLLECTIONS),
                [],
            )
            if years:
                collections_to_query = [
                    year_to_collection[y] for y in years if y in year_to_collection
                ] + exchange_cols
            else:
                collections_to_query = exchange_cols
            # Importation équipement : compléter avec loi / décrets investissement
            if is_import_equipment_question(question):
                investment_cols = _append_existing_collections(
                    self.client,
                    list(INVESTMENT_COLLECTIONS),
                    [],
                )
                collections_to_query = list(collections_to_query) + [
                    c for c in investment_cols if c not in collections_to_query
                ]
            # TRE général : lois de finances + code des changes (avantages fiscaux + change)
            if is_tre_general_question(question) or intent.get("is_tre_general"):
                finance_cols = [
                    c for c in year_to_collection.values() if c not in collections_to_query
                ]
                collections_to_query = list(collections_to_query) + finance_cols
        elif is_tre_general_question(question) or intent.get("is_tre_general"):
            exchange_cols = _append_existing_collections(
                self.client,
                list(EXCHANGE_COLLECTIONS),
                [],
            )
            collections_to_query = list(collections_to_query) + [
                c for c in exchange_cols if c not in collections_to_query
            ]
        elif not year_to_collection:
            print(
                f"Aucune collection trouvee avec le prefixe '{COLLECTION_PREFIX}_'. "
                f"Avez-vous lance Ingest_qdrant.py ?",
                file=sys.stderr,
            )
            return []

        # Agent sociétés commerciales : collection company_code en priorité
        if (
            intent.get("_force_company_retrieval")
            or intent.get("legal_domain") == "company"
        ) and not is_exchange:
            company_cols = _append_existing_collections(
                self.client,
                list(COMPANY_COLLECTIONS),
                [],
            )
            if company_cols:
                collections_to_query = company_cols

        # Prioriser loi/décrets investissement — sauf questions fiscales LF (TVA, exonération…)
        finance_fiscal = (
            intent.get("legal_domain") == "finance"
            and not retrieval_ctx.has_project
        )
        if not is_exchange and retrieval_ctx.has_project and not finance_fiscal:
            investment_cols: List[str] = []
            for coll in INVESTMENT_COLLECTIONS:
                try:
                    if self.client.collection_exists(coll):
                        investment_cols.append(coll)
                except Exception:
                    pass
            collections_to_query = investment_cols + [
                c for c in collections_to_query if c not in investment_cols
            ]

        from knowledge.regional_development_retrieval import is_regional_development_question

        if (
            not is_exchange
            and is_regional_development_question(question)
            and not retrieval_ctx.has_project
        ):
            investment_cols = _append_existing_collections(
                self.client,
                list(INVESTMENT_COLLECTIONS),
                [],
            )
            collections_to_query = investment_cols + [
                c for c in collections_to_query if c not in investment_cols
            ]

        from knowledge.export_incentives_retrieval import is_export_incentives_question

        if not is_exchange and is_export_incentives_question(question):
            investment_cols = _append_existing_collections(
                self.client,
                list(INVESTMENT_COLLECTIONS),
                [],
            )
            collections_to_query = investment_cols + [
                c for c in collections_to_query if c not in investment_cols
            ]

        # Agent investissement dédié (orchestrateur multi-domaines)
        if (
            intent.get("_force_investment_retrieval")
            and not is_exchange
            and intent.get("legal_domain") != "company"
            and not intent.get("_force_company_retrieval")
        ):
            investment_cols = _append_existing_collections(
                self.client,
                list(INVESTMENT_COLLECTIONS),
                [],
            )
            collections_to_query = investment_cols + [
                c for c in collections_to_query if c not in investment_cols
            ]

        # Code des sociétés commerciales — création / constitution / SARL / formalités
        # (agents non-company : complément ; agent company : déjà forcé ci-dessus)
        from investment_engine.domain_detection import is_company_law_question

        if (
            not intent.get("_force_company_retrieval")
            and intent.get("legal_domain") != "company"
            and (is_company_law_question(question) or intent.get("is_company_law"))
        ):
            company_cols = _append_existing_collections(
                self.client,
                list(COMPANY_COLLECTIONS),
                [],
            )
            collections_to_query = list(collections_to_query) + [
                c for c in company_cols if c not in collections_to_query
            ]

        if not collections_to_query:
            return []

        tag_filter = None
        if detected_tags:
            filter_values: List[str] = []
            for tag in detected_tags[:3]:
                filter_values.extend(resolve_filter_tag_values(tag))
            filter_values = list(dict.fromkeys(filter_values))
            tag_filter = qm.Filter(
                must=[qm.FieldCondition(key="tags", match=qm.MatchAny(any=filter_values))]
            )

        years_list = intent.get("years") or []
        dbg = _init_debug_state(intent)
        dbg["collections_queried"] = list(collections_to_query)
        trace_stages: Optional[List[Dict]] = None
        if intent.get("_trace_retrieval"):
            trace_stages = intent.setdefault("_trace_stages", [])

        from knowledge.comparison_extraction import (
            DualComparisonSubjects,
            _clean_subject,
            _short_label,
            build_subject_retrieval_query,
            extract_dual_comparison_subjects,
        )
        from knowledge.exchange_topics import is_comparaison_resident_non_resident

        exchange_status_cmp = is_comparaison_resident_non_resident(question)
        if exchange_status_cmp:
            intent["exchange_status_comparison"] = True

        # Dual subjects must come from the original ask / plan subjects — never from
        # the globally enriched derived_search_query (pollutes Entity B).
        subject_source = (intent.get("_original_question") or question or "").strip()
        dual_subjects = extract_dual_comparison_subjects(subject_source, intent=intent)
        plan_subjects = [
            str(s).strip()
            for s in (intent.get("_comparison_subjects") or [])
            if str(s).strip() and not str(s).strip().isdigit()
        ]
        if len(plan_subjects) >= 2:
            dual_subjects = DualComparisonSubjects(
                subject_a=_clean_subject(plan_subjects[0]),
                subject_b=_clean_subject(plan_subjects[1]),
                label_a=_short_label(plan_subjects[0]),
                label_b=_short_label(plan_subjects[1]),
            )
        from investment_engine.domain_detection import is_exchange_question

        def _exchange_dual_comparison() -> bool:
            source = subject_source or question
            if not is_exchange_question(source):
                return False
            if exchange_status_cmp:
                return True
            if not dual_subjects:
                return False
            combined = f"{dual_subjects.subject_a} {dual_subjects.subject_b}".casefold()
            return bool(
                re.search(
                    r"transfert|compte|devise|change|import|export|rapatri|convertible|capitaux|investissement",
                    combined,
                )
            )

        if (
            dual_subjects
            and not (intent.get("is_comparison") and len(years_list) >= 2)
            and (not is_exchange or _exchange_dual_comparison())
        ):
            if exchange_status_cmp or (is_exchange and _exchange_dual_comparison()):
                collections_to_query = _append_existing_collections(
                    self.client,
                    list(EXCHANGE_COLLECTIONS),
                    [],
                )
                dbg["collections_queried"] = list(collections_to_query)
            else:
                investment_cols = _append_existing_collections(
                    self.client,
                    list(INVESTMENT_COLLECTIONS),
                    [],
                )
                collections_to_query = list(collections_to_query) + [
                    c for c in investment_cols if c not in collections_to_query
                ]
                dbg["collections_queried"] = list(collections_to_query)
            return self._hybrid_search_dual_subject(
                question,
                intent,
                dual_subjects,
                collections_to_query,
                tag_filter,
                retrieval_ctx,
            )

        if intent.get("is_comparison") and len(years_list) >= 2:
            dense_vec = self.embed_dense(expanded_question)
            sparse_vec = self.embed_sparse(expanded_question)
            return self._hybrid_search_comparison(
                question, intent, years_list, year_to_collection,
                dense_vec, sparse_vec, tag_filter, retrieval_ctx,
            )

        t_retrieval = time.perf_counter()
        is_tre_general = bool(
            is_tre_general_question(question) or intent.get("is_tre_general")
        )
        if use_multi_query and is_tre_general and not plan_authoritative:
            finance_cols = list(year_to_collection.values())
            exchange_cols = _append_existing_collections(
                self.client,
                list(EXCHANGE_COLLECTIONS),
                [],
            )
            fiscal_subs, change_subs = tre_general_dual_sub_queries()
            candidate_lists: List[List[Dict]] = []
            for sq in fiscal_subs:
                dense_vec = self.embed_dense(sq)
                sparse_vec = self.embed_sparse(sq)
                candidate_lists.append(
                    self._retrieve_from_qdrant(
                        finance_cols,
                        dense_vec,
                        sparse_vec,
                        tag_filter,
                        show_debug=False,
                    )
                )
            for sq in change_subs:
                dense_vec = self.embed_dense(sq)
                sparse_vec = self.embed_sparse(sq)
                candidate_lists.append(
                    self._retrieve_from_qdrant(
                        exchange_cols,
                        dense_vec,
                        sparse_vec,
                        tag_filter,
                        show_debug=False,
                    )
                )
            all_candidates = merge_multi_query_candidates(candidate_lists)
            if trace_stages is not None:
                from knowledge.retrieval_trace import append_trace_stage

                append_trace_stage(trace_stages, "multi_query_merged", all_candidates)
            topic_tier = "tre_dual_domain"
            intent["_debug"]["embedding_query"] = fiscal_subs + change_subs
            intent["_debug"]["tre_dual_retrieval"] = True
        elif use_multi_query:
            candidate_lists: List[List[Dict]] = []
            for sq in sub_queries:
                dense_vec = self.embed_dense(sq)
                sparse_vec = self.embed_sparse(sq)
                candidate_lists.append(
                    self._retrieve_from_qdrant(
                        collections_to_query,
                        dense_vec,
                        sparse_vec,
                        tag_filter,
                        show_debug=False,
                    )
                )
            all_candidates = merge_multi_query_candidates(candidate_lists)
            if trace_stages is not None:
                from knowledge.retrieval_trace import append_trace_stage

                append_trace_stage(trace_stages, "multi_query_merged", all_candidates)
            from knowledge.export_incentives_retrieval import (
                is_export_incentives_question,
                supplement_export_incentive_candidates,
            )

            if is_export_incentives_question(question):
                all_candidates = supplement_export_incentive_candidates(
                    all_candidates,
                    question=question,
                    retrieve_fn=lambda sq: self._retrieve_from_qdrant(
                        collections_to_query,
                        self.embed_dense(sq),
                        self.embed_sparse(sq),
                        tag_filter,
                        show_debug=False,
                    ),
                )
            from knowledge.tva_retrieval import (
                is_tva_rate_question,
                supplement_tva_rate_candidates,
            )

            if is_tva_rate_question(question):
                all_candidates = supplement_tva_rate_candidates(
                    all_candidates,
                    question=question,
                    retrieve_fn=lambda sq: self._retrieve_from_qdrant(
                        collections_to_query,
                        self.embed_dense(sq),
                        self.embed_sparse(sq),
                        tag_filter,
                        show_debug=False,
                    ),
                    client=self.client,
                    collections=collections_to_query,
                )
            from knowledge.pme_retrieval import (
                is_pme_fiscal_question,
                supplement_pme_fiscal_candidates,
            )

            if is_pme_fiscal_question(question):
                all_candidates = supplement_pme_fiscal_candidates(
                    all_candidates,
                    question=question,
                    retrieve_fn=lambda sq: self._retrieve_from_qdrant(
                        collections_to_query,
                        self.embed_dense(sq),
                        self.embed_sparse(sq),
                        tag_filter,
                        show_debug=False,
                    ),
                    client=self.client,
                    collections=collections_to_query,
                )
            topic_tier = "multi_query"
            intent["_debug"]["embedding_query"] = " | ".join(sub_queries[:4])
            intent["_debug"]["sub_queries"] = sub_queries
        elif is_exchange:
            dense_vec = self.embed_dense(expanded_question)
            sparse_vec = self.embed_sparse(expanded_question)
            all_candidates, topic_tier = self._retrieve_exchange_with_topic_progression(
                collections_to_query,
                dense_vec,
                sparse_vec,
                intent,
                question,
            )
            dbg["exchange_topic"] = intent.get("exchange_topic")
            dbg["exchange_topic_tier"] = topic_tier
        else:
            dense_vec = self.embed_dense(expanded_question)
            sparse_vec = self.embed_sparse(expanded_question)
            all_candidates = self._retrieve_from_qdrant(
                collections_to_query,
                dense_vec,
                sparse_vec,
                tag_filter,
                show_debug=False,
                trace_stages=trace_stages,
            )
            topic_tier = None

        from knowledge.tva_retrieval import (
            is_tva_rate_question as _is_tva_rate_q,
            supplement_tva_rate_candidates as _supplement_tva,
        )

        if _is_tva_rate_q(question) and not use_multi_query:
            all_candidates = _supplement_tva(
                all_candidates,
                question=question,
                retrieve_fn=lambda sq: self._retrieve_from_qdrant(
                    collections_to_query,
                    self.embed_dense(sq),
                    self.embed_sparse(sq),
                    tag_filter,
                    show_debug=False,
                ),
                client=self.client,
                collections=collections_to_query,
            )

        from knowledge.pme_retrieval import (
            is_pme_fiscal_question as _is_pme_fiscal_q,
            supplement_pme_fiscal_candidates as _supplement_pme_fiscal,
        )

        if _is_pme_fiscal_q(question) and not use_multi_query:
            all_candidates = _supplement_pme_fiscal(
                all_candidates,
                question=question,
                retrieve_fn=lambda sq: self._retrieve_from_qdrant(
                    collections_to_query,
                    self.embed_dense(sq),
                    self.embed_sparse(sq),
                    tag_filter,
                    show_debug=False,
                ),
                client=self.client,
                collections=collections_to_query,
            )

        dbg["retrieval_time_ms"] = (time.perf_counter() - t_retrieval) * 1000
        dbg["retrieved_count"] = len(all_candidates)
        dbg["retrieved_by_collection"] = _count_by_collection(all_candidates)
        if trace_stages is not None:
            from knowledge.retrieval_trace import append_trace_stage

            append_trace_stage(trace_stages, "candidates_after_retrieval", all_candidates)

        filtered_candidates, reject_log = filter_and_score_candidates(
            all_candidates, retrieval_ctx, intent=intent,
        )
        from knowledge.regional_development_retrieval import filter_regional_investment_chunks

        filtered_candidates = filter_regional_investment_chunks(
            filtered_candidates, question=question,
        )
        from knowledge.export_incentives_retrieval import filter_export_incentive_chunks

        filtered_candidates = filter_export_incentive_chunks(
            filtered_candidates, question=question,
        )
        dbg["business_filter_rejects"] = reject_log
        dbg["filtered_count"] = len(filtered_candidates)
        dbg["top5_before_rerank"] = filtered_candidates[:5]
        if trace_stages is not None:
            from knowledge.retrieval_trace import append_trace_stage

            append_trace_stage(trace_stages, "after_business_filters", filtered_candidates)

        if not filtered_candidates:
            return []

        t_rerank = time.perf_counter()
        rerank_q = rerank_query_from_context(question, intent)
        # investment_assistant : seuil LLM appliqué en aval (0.07), pas ici
        defer_threshold = bool(intent.get("_defer_rerank_threshold"))
        reranked = self._rerank(
            rerank_q,
            filtered_candidates,
            intent,
            show_debug=False,
            apply_threshold=not defer_threshold,
        )
        if trace_stages is not None:
            from knowledge.retrieval_trace import append_trace_stage

            all_reranked = (intent.get("_debug") or {}).get("_all_reranked") or reranked
            append_trace_stage(trace_stages, "reranker", all_reranked)
        from knowledge.person_type_extraction import apply_person_type_rerank_penalty

        reranked = apply_person_type_rerank_penalty(
            reranked,
            person_type=intent.get("person_type"),
        )
        from knowledge.pme_retrieval import apply_pme_rerank_adjustment

        reranked = apply_pme_rerank_adjustment(reranked, question=question)
        from knowledge.regional_development_retrieval import (
            apply_regional_development_rerank_adjustment,
        )

        reranked = apply_regional_development_rerank_adjustment(
            reranked, question=question,
        )
        from knowledge.export_incentives_retrieval import (
            apply_export_incentives_rerank_adjustment,
        )

        reranked = apply_export_incentives_rerank_adjustment(
            reranked, question=question,
        )
        from knowledge.incentive_loss_retrieval import (
            apply_incentive_loss_rerank_adjustment,
        )

        reranked = apply_incentive_loss_rerank_adjustment(
            reranked, question=question,
        )
        from knowledge.tva_retrieval import apply_tva_rerank_adjustment

        reranked = apply_tva_rerank_adjustment(reranked, question=question)
        if trace_stages is not None:
            from knowledge.retrieval_trace import append_trace_stage

            append_trace_stage(trace_stages, "after_rerank_adjustments", reranked)
        dbg["rerank_time_ms"] = (time.perf_counter() - t_rerank) * 1000
        dbg["reranked_count"] = dbg.get("_all_reranked_count", len(all_candidates))
        dbg["reranked_by_collection"] = _count_by_collection(
            dbg.get("_all_reranked") or reranked
        )
        dbg["top5_after_rerank"] = dbg.get("_all_reranked_top5") or reranked[:5]

        if defer_threshold:
            return reranked
        return reranked[:RERANK_OUTPUT_TOP_K]

    def _hybrid_search_comparison(
        self,
        question: str,
        intent: Dict,
        years: List[int],
        year_to_collection: Dict[int, str],
        dense_vec: List[float],
        sparse_vec: qm.SparseVector,
        tag_filter: Optional[qm.Filter],
        retrieval_ctx=None,
    ) -> List[Dict]:
        """Pipeline comparaison : recherche independante par annee.

        Pour chaque annee :
          Dense Top50 + BM25 Top50 -> RRF Top20 -> Reranker -> Top5
        Puis fusion : Top5(annee1) + Top5(annee2) = max 10 chunks au LLM.
        """
        per_year_top5: Dict[int, List[Dict]] = {}
        all_chunks: List[Dict] = []
        pre_rerank_pool: List[Dict] = []
        post_rerank_pool: List[Dict] = []
        dbg = _init_debug_state(intent)
        retrieval_ms = 0.0
        rerank_ms = 0.0

        for year in years:
            collection = year_to_collection.get(year)
            if not collection:
                print(f"Avertissement: aucune collection pour l'annee {year}.", file=sys.stderr)
                per_year_top5[year] = []
                continue

            t0 = time.perf_counter()
            candidates = self._retrieve_from_qdrant(
                [collection], dense_vec, sparse_vec, tag_filter,
                show_debug=False, rrf_limit=COMPARISON_RRF_TOP_K,
            )
            retrieval_ms += (time.perf_counter() - t0) * 1000
            pre_rerank_pool.extend(candidates)

            if not candidates:
                per_year_top5[year] = []
                continue

            if retrieval_ctx is not None and retrieval_ctx.has_project:
                candidates, _ = filter_and_score_candidates(candidates, retrieval_ctx)

            if not candidates:
                per_year_top5[year] = []
                continue

            t1 = time.perf_counter()
            rerank_q = rerank_query_from_context(question, intent)
            reranked = self._rerank(
                rerank_q, candidates, intent, show_debug=False, apply_threshold=False,
            )
            rerank_ms += (time.perf_counter() - t1) * 1000
            post_rerank_pool.extend(reranked)

            year_top5 = reranked[:COMPARISON_PER_YEAR_TOP]
            per_year_top5[year] = year_top5
            all_chunks.extend(year_top5)

        dbg["retrieval_time_ms"] = retrieval_ms
        dbg["rerank_time_ms"] = rerank_ms
        dbg["retrieved_count"] = len(pre_rerank_pool)
        dbg["reranked_count"] = len(post_rerank_pool)
        dbg["top5_before_rerank"] = sorted(
            pre_rerank_pool, key=lambda c: c.get("rrf_score", 0), reverse=True,
        )[:5]
        dbg["top5_after_rerank"] = sorted(
            post_rerank_pool, key=lambda c: c.get("rerank_score", 0), reverse=True,
        )[:5]

        intent["per_year_chunks"] = per_year_top5
        intent["comparison_retrieval"] = True

        return all_chunks

    def _collections_for_comparison_subject(
        self,
        subject: str,
        fallback: List[str],
    ) -> List[str]:
        """Preferred collections for one comparison subject — reuse domain routing."""
        from investment_engine.domain_detection import (
            EXCHANGE_COLLECTIONS,
            INVESTMENT_COLLECTIONS,
            detect_legal_domain,
            is_exchange_question,
        )

        low = (subject or "").casefold()
        if "devise" in low or "convertible" in low or (
            is_exchange_question(subject) and "bancaire" not in low
        ):
            cols = _append_existing_collections(
                self.client, list(EXCHANGE_COLLECTIONS), [],
            )
            return cols or list(fallback)

        domain = detect_legal_domain(subject)
        preferred: List[str] = []
        if "bancaire" in low or "banque" in low or domain == "finance":
            preferred.extend(self.list_year_collections().values())
            preferred.extend(
                _append_existing_collections(
                    self.client, list(EXCHANGE_COLLECTIONS), [],
                )
            )
        elif domain == "investment":
            preferred.extend(
                _append_existing_collections(
                    self.client, list(INVESTMENT_COLLECTIONS), [],
                )
            )
            preferred.extend(
                _append_existing_collections(
                    self.client, list(EXCHANGE_COLLECTIONS), [],
                )
            )
        elif domain == "exchange" or is_exchange_question(subject):
            preferred.extend(
                _append_existing_collections(
                    self.client, list(EXCHANGE_COLLECTIONS), [],
                )
            )

        # Dedupe while preserving order
        seen: set = set()
        out: List[str] = []
        for c in preferred:
            if c and c not in seen:
                seen.add(c)
                out.append(c)
        return out or list(fallback)

    def _hybrid_search_dual_subject(
        self,
        question: str,
        intent: Dict,
        dual_subjects,
        collections: List[str],
        tag_filter: Optional[qm.Filter],
        retrieval_ctx=None,
    ) -> List[Dict]:
        """Pipeline comparaison A vs B : recherche indépendante par sujet."""
        from knowledge.comparison_extraction import build_subject_retrieval_query

        per_subject_top5: Dict[str, List[Dict]] = {}
        all_chunks: List[Dict] = []
        pre_rerank_pool: List[Dict] = []
        post_rerank_pool: List[Dict] = []
        dbg = _init_debug_state(intent)
        retrieval_ms = 0.0
        rerank_ms = 0.0
        per_subject_meta: Dict[str, Dict] = {}

        subjects = (
            ("a", dual_subjects.subject_a, dual_subjects.label_a),
            ("b", dual_subjects.subject_b, dual_subjects.label_b),
        )

        for key, subject, _label in subjects:
            from knowledge.comparison_retrieval import (
                build_subject_qdrant_filter,
                filter_comparison_candidates,
                tags_for_comparison_subject,
            )

            query = build_subject_retrieval_query(subject)
            subject_collections = self._collections_for_comparison_subject(
                subject, collections,
            )
            subject_tags = tags_for_comparison_subject(subject)
            subject_filter = build_subject_qdrant_filter(subject_tags)
            per_subject_meta[key] = {
                "subject": subject,
                "query": query,
                "collections": list(subject_collections),
            }
            t0 = time.perf_counter()
            dense_vec = self.embed_dense(query)
            sparse_vec = self.embed_sparse(query)
            candidates = self._retrieve_from_qdrant(
                subject_collections,
                dense_vec,
                sparse_vec,
                subject_filter or tag_filter,
                show_debug=False,
                rrf_limit=COMPARISON_RRF_TOP_K,
            )
            if not candidates and subject_filter:
                candidates = self._retrieve_from_qdrant(
                    subject_collections,
                    dense_vec,
                    sparse_vec,
                    tag_filter,
                    show_debug=False,
                    rrf_limit=COMPARISON_RRF_TOP_K,
                )
            retrieval_ms += (time.perf_counter() - t0) * 1000
            pre_rerank_pool.extend(candidates)

            if not candidates:
                per_subject_top5[key] = []
                continue

            candidates = filter_comparison_candidates(candidates, subject)

            if retrieval_ctx is not None and getattr(retrieval_ctx, "has_project", False):
                candidates, _ = filter_and_score_candidates(candidates, retrieval_ctx)

            if not candidates:
                per_subject_top5[key] = []
                continue

            t1 = time.perf_counter()
            reranked = self._rerank(
                query, candidates, intent, show_debug=False, apply_threshold=False,
            )
            rerank_ms += (time.perf_counter() - t1) * 1000
            reranked = filter_comparison_candidates(reranked, subject)
            post_rerank_pool.extend(reranked)

            subject_top5 = reranked[:COMPARISON_PER_YEAR_TOP]
            per_subject_top5[key] = subject_top5
            all_chunks.extend(subject_top5)

        dbg["retrieval_time_ms"] = retrieval_ms
        dbg["rerank_time_ms"] = rerank_ms
        dbg["retrieved_count"] = len(pre_rerank_pool)
        dbg["reranked_count"] = len(post_rerank_pool)
        dbg["top5_before_rerank"] = sorted(
            pre_rerank_pool, key=lambda c: c.get("rrf_score", 0), reverse=True,
        )[:5]
        dbg["top5_after_rerank"] = sorted(
            post_rerank_pool, key=lambda c: c.get("rerank_score", 0), reverse=True,
        )[:5]

        intent["dual_subject_chunks"] = per_subject_top5
        intent["dual_comparison_subjects"] = {
            "subject_a": dual_subjects.subject_a,
            "subject_b": dual_subjects.subject_b,
            "label_a": dual_subjects.label_a,
            "label_b": dual_subjects.label_b,
        }
        intent["dual_subject_retrieval_meta"] = per_subject_meta
        intent["comparison_retrieval"] = True
        intent["comparison_mode"] = "dual_subject"

        return all_chunks

    def _point_to_payload(self, point, collection_name: str, score_key: str, score_value: float) -> Dict:
        payload = dict(point.payload)
        payload["point_id"] = str(point.id)
        payload["collection"] = collection_name
        payload[score_key] = round(float(score_value), 4)
        return payload

    def _search_single_vector(
        self,
        collection_name: str,
        query_vec,
        using: str,
        score_key: str,
        query_filter: Optional[qm.Filter],
        limit: int,
    ) -> List[Dict]:
        try:
            result = self.client.query_points(
                collection_name=collection_name,
                query=query_vec,
                using=using,
                query_filter=query_filter,
                limit=limit,
                with_payload=True,
            )
            rows = []
            for p in result.points:
                if p.score is None:
                    continue
                rows.append(self._point_to_payload(p, collection_name, score_key, p.score))
            return rows
        except Exception as e:
            print(f"Avertissement: recherche {using} impossible sur '{collection_name}' ({e!r})", file=sys.stderr)
            return []

    @staticmethod
    def _merge_best_score(rows: List[Dict], score_key: str, top_k: int) -> List[Dict]:
        """Dedupe par point_id, garde le meilleur score, retourne le top-K global."""
        by_id: Dict[str, Dict] = {}
        for row in rows:
            pid = row["point_id"]
            if pid not in by_id or row.get(score_key, -1) > by_id[pid].get(score_key, -1):
                by_id[pid] = row
        return sorted(by_id.values(), key=lambda r: r.get(score_key, -1), reverse=True)[:top_k]

    @staticmethod
    def _rrf_fuse(
        dense_ranked: List[Dict],
        bm25_ranked: List[Dict],
        payloads_by_id: Dict[str, Dict],
        k: int = RRF_K,
    ) -> List[Dict]:
        """Fusion RRF : score = sum(1 / (k + rank)) sur chaque liste (rank 1-indexe)."""
        rrf_scores: Dict[str, float] = {}

        for rank, row in enumerate(dense_ranked, start=1):
            pid = row["point_id"]
            rrf_scores[pid] = rrf_scores.get(pid, 0.0) + 1.0 / (k + rank)
            if pid not in payloads_by_id:
                payloads_by_id[pid] = dict(row)

        for rank, row in enumerate(bm25_ranked, start=1):
            pid = row["point_id"]
            rrf_scores[pid] = rrf_scores.get(pid, 0.0) + 1.0 / (k + rank)
            if pid not in payloads_by_id:
                payloads_by_id[pid] = dict(row)
            elif row.get("bm25_score") is not None:
                payloads_by_id[pid]["bm25_score"] = row["bm25_score"]

        for row in dense_ranked:
            pid = row["point_id"]
            if row.get("dense_score") is not None:
                if pid not in payloads_by_id:
                    payloads_by_id[pid] = dict(row)
                else:
                    payloads_by_id[pid]["dense_score"] = row["dense_score"]

        fused: List[Dict] = []
        for pid, score in sorted(rrf_scores.items(), key=lambda kv: kv[1], reverse=True):
            payload = dict(payloads_by_id[pid])
            payload["rrf_score"] = round(score, 4)
            fused.append(payload)
        return fused

    def _retrieve_exchange_with_topic_progression(
        self,
        collections_to_query: List[str],
        dense_vec: List[float],
        sparse_vec: qm.SparseVector,
        intent: Dict,
        question: str,
    ) -> Tuple[List[Dict], Optional[Any]]:
        """Retrieval changes : filtre topic strict → similaire → général."""
        from knowledge.exchange_topics import (
            MIN_TOPIC_HITS_BEFORE_BROADEN,
            build_qdrant_topic_filter,
            detect_question_topic,
            topic_search_tiers,
        )

        topic = intent.get("exchange_topic") or detect_question_topic(question)
        intent["exchange_topic"] = topic

        last_candidates: List[Dict] = []
        last_tier: Optional[Any] = None

        for tier in topic_search_tiers(topic):
            topic_filter = build_qdrant_topic_filter(tier)
            candidates = self._retrieve_from_qdrant(
                collections_to_query,
                dense_vec,
                sparse_vec,
                topic_filter,
                show_debug=False,
                allow_filter_fallback=topic_filter is None,
            )
            last_candidates = candidates
            last_tier = tier
            if len(candidates) >= MIN_TOPIC_HITS_BEFORE_BROADEN or tier is None:
                return candidates, last_tier

        return last_candidates, last_tier

    def _retrieve_from_qdrant(
        self,
        collections_to_query: List[str],
        dense_vec: List[float],
        sparse_vec: qm.SparseVector,
        tag_filter: Optional[qm.Filter],
        show_debug: bool = True,
        rrf_limit: int = RRF_TOP_K,
        allow_filter_fallback: bool = True,
        trace_stages: Optional[List[Dict]] = None,
    ) -> List[Dict]:
        """Pipeline : Dense top-50 + BM25 top-50 -> RRF -> top `rrf_limit`."""
        dense_rows: List[Dict] = []
        bm25_rows: List[Dict] = []
        payloads_by_id: Dict[str, Dict] = {}

        for collection_name in collections_to_query:
            dense_pts = self._search_single_vector(
                collection_name, dense_vec, DENSE_VECTOR_NAME, "dense_score", tag_filter, DENSE_TOP_K
            )
            if tag_filter is not None and not dense_pts and allow_filter_fallback:
                dense_pts = self._search_single_vector(
                    collection_name, dense_vec, DENSE_VECTOR_NAME, "dense_score", None, DENSE_TOP_K
                )

            bm25_pts = self._search_single_vector(
                collection_name, sparse_vec, SPARSE_VECTOR_NAME, "bm25_score", tag_filter, BM25_TOP_K
            )
            if tag_filter is not None and not bm25_pts and allow_filter_fallback:
                bm25_pts = self._search_single_vector(
                    collection_name, sparse_vec, SPARSE_VECTOR_NAME, "bm25_score", None, BM25_TOP_K
                )

            dense_rows.extend(dense_pts)
            bm25_rows.extend(bm25_pts)

        dense_top50 = self._merge_best_score(dense_rows, "dense_score", DENSE_TOP_K)
        bm25_top50 = self._merge_best_score(bm25_rows, "bm25_score", BM25_TOP_K)

        rrf_all = self._rrf_fuse(dense_top50, bm25_top50, payloads_by_id)
        top_rrf = rrf_all[:rrf_limit]

        if trace_stages is not None:
            from knowledge.retrieval_trace import append_trace_stage

            append_trace_stage(trace_stages, "dense_search", dense_top50)
            append_trace_stage(trace_stages, "bm25_search", bm25_top50)
            append_trace_stage(trace_stages, "rrf_fusion", rrf_all)
            append_trace_stage(trace_stages, "top_rrf", top_rrf)

        return top_rrf

    def _rerank(
        self, question: str, payloads: List[Dict],
        intent: Optional[Dict] = None, show_debug: bool = True,
        apply_threshold: bool = True,
        passage_mode: Optional[RerankPassageMode] = None,
    ) -> List[Dict]:
        """Cross-encoder reranking : score chaque paire (CE query, passage).

        CE query comes from ``rerank_query_for_intent`` (reuses prepared
        ``RetrievalContext.rerank_query`` when specialized; see P14).
        """
        if not payloads:
            return []

        intent = intent or {}
        rerank_question = rerank_query_for_intent(question, intent)
        min_score = rerank_min_score_for_intent(intent)

        pairs = []
        effective_mode = passage_mode or intent.get("_rerank_passage_mode")
        for p in payloads:
            passage = build_rerank_passage(
                p, rerank_question, mode=effective_mode,
            )
            pairs.append((rerank_question, passage))

        with torch.no_grad():
            inputs = self.reranker_tokenizer(
                pairs,
                padding=True,
                truncation=True,
                max_length=256,
                return_tensors="pt",
            )
            inputs = move_batch_to_device(inputs, self.device)
            logits = self.reranker_model(**inputs).logits.view(-1).float()
            scores = torch.sigmoid(logits).tolist()

        scored = sorted(zip(scores, payloads), key=lambda sp: sp[0], reverse=True)
        ranked: List[Dict] = []
        all_scored: List[Dict] = []
        for score, payload in scored:
            enriched = dict(payload)
            enriched["rerank_score"] = round(score, 4)
            all_scored.append(enriched)
            if apply_threshold and score < min_score:
                continue
            ranked.append(enriched)

        # Fallback anti-silence : si moins de 3 candidats franchissent le seuil,
        # conserver au moins les 3 meilleurs candidats pour éviter un contexte vide
        if apply_threshold and len(ranked) < 3 and len(all_scored) > 0:
            for cand in all_scored:
                if cand not in ranked and cand.get("rerank_score", 0) >= 0.001:
                    ranked.append(cand)
                if len(ranked) >= 3:
                    break

        if DEBUG and intent is not None:
            dbg = intent.setdefault("_debug", {})
            dbg["_all_reranked_count"] = len(all_scored)
            dbg["_all_reranked"] = all_scored
            dbg["_all_reranked_top5"] = all_scored[:5]

        return ranked if apply_threshold else all_scored


def _chunk_dedupe_key(chunk: Dict):
    return (
        chunk.get("point_id")
        or chunk.get("article_key")
        or (chunk.get("fiscal_year"), chunk.get("article_label"), chunk.get("chunk_index"))
    )


def select_balanced_comparison_chunks(
    per_year_ranked: Dict[int, List[Dict]],
    years: List[int],
    per_year_quota: int = COMPARISON_PER_YEAR_TOP,
    total: int = RERANK_OUTPUT_TOP_K,
) -> List[Dict]:
    """Compose un top-K equilibre : N chunks par annee citee, puis complément global."""
    selected: List[Dict] = []
    seen = set()

    for year in years:
        year_chunks = group_by_article(per_year_ranked.get(year, []))
        for chunk in year_chunks[:per_year_quota]:
            key = _chunk_dedupe_key(chunk)
            if key in seen:
                continue
            seen.add(key)
            selected.append(chunk)

    if len(selected) < total:
        pool: List[Dict] = []
        for year in years:
            pool.extend(per_year_ranked.get(year, []))
        pool.sort(key=lambda c: c.get("rerank_score", 0), reverse=True)
        for chunk in pool:
            if len(selected) >= total:
                break
            key = _chunk_dedupe_key(chunk)
            if key in seen:
                continue
            seen.add(key)
            selected.append(chunk)

    return selected[:total]


def group_by_article(payloads: List[Dict]) -> List[Dict]:
    """Deduplique les sous-chunks d'un meme article en conservant l'ordre
    du reranker (ne PAS re-trier par numero d'article)."""
    grouped: Dict = {}
    order: List = []
    for p in payloads:
        key = p.get("article_key") or (
            p.get("collection"),
            p.get("number") or p.get("fiscal_year"),
            p.get("article_label") or p.get("article"),
        )
        if key not in grouped:
            grouped[key] = p
            order.append(key)
    return [grouped[k] for k in order]


def select_articles_balanced(articles: List[Dict], intent: Dict) -> List[Dict]:
    """Pour les comparaisons inter-annees, garantit une representation par
    annee au lieu de laisser une seule loi dominer le top-K global."""
    if not intent.get("is_comparison"):
        return articles

    years = intent.get("years") or sorted({a["fiscal_year"] for a in articles if a.get("fiscal_year")})
    if len(years) < 2:
        return articles

    per_year: Dict[int, List[Dict]] = defaultdict(list)
    for article in articles:
        year = article.get("fiscal_year")
        if year is not None:
            per_year[year].append(article)

    selected: List[Dict] = []
    seen = set()
    for year in years:
        for article in per_year.get(year, [])[:PER_YEAR_TOP_K]:
            key = article.get("article_key") or (article.get("fiscal_year"), article.get("article_label"))
            if key in seen:
                continue
            seen.add(key)
            selected.append(article)

    for article in articles:
        key = article.get("article_key") or (article.get("fiscal_year"), article.get("article_label"))
        if key in seen:
            continue
        seen.add(key)
        selected.append(article)
        if len(selected) >= FINAL_TOP_K_COMPARISON:
            break

    return selected


# ----------------------------------------------------------------------------
# 4) VUE DE COMPARAISON INTER-ANNEES (inchange)
# ----------------------------------------------------------------------------
def build_comparison_view(articles: List[Dict], intent: Optional[Dict] = None) -> str:
    """Comparaison inter-annees.

  - Si un tag thematique est detecte (ex. TVA), on compare les articles
    de chaque annee portant ce tag (pas le meme numero d'article).
  - Sinon, fallback sur le meme numero d'article entre annees.
    """
    intent = intent or {}
    focus_tags = intent.get("tags") or []

    if focus_tags:
        by_year_tag: Dict[int, List[Dict]] = defaultdict(list)
        for article in articles:
            article_tags = set(article.get("tags") or [])
            if article_tags & set(focus_tags):
                if theme_matches(article, _tag_keywords(intent), strict_theme=False):
                    by_year_tag[article["fiscal_year"]].append(article)

        years = intent.get("years") or sorted(by_year_tag.keys())
        if len(years) >= 2 and any(by_year_tag.get(y) for y in years):
            blocks = []
            tag_label = ", ".join(focus_tags)
            blocks.append(f"### Comparaison thematique ({tag_label}) par annee fiscale")
            for year in years:
                year_articles = by_year_tag.get(year, [])
                if not year_articles:
                    blocks.append(f"\n[ANNEE {year}] Aucun article pertinent trouve pour ce theme.")
                    continue
                for article in year_articles[:PER_YEAR_TOP_K]:
                    blocks.append(
                        f"\n[ANNEE {year} | Loi {article['law_number']} | {article['article_label']} "
                        f"| statut: {article['status']} | score: {article.get('rerank_score', 'n/a')}]\n"
                        f"Theme: {article.get('theme', '')}\n"
                        f"{_truncate_article_text(article)}\n"
                    )
            return "\n".join(blocks)

    by_number: Dict[int, Dict[int, Dict]] = defaultdict(dict)
    for a in articles:
        if a.get("article_number") is not None:
            by_number[a["article_number"]][a["fiscal_year"]] = a

    blocks = []
    for number in sorted(by_number.keys()):
        years_dict = by_number[number]
        if len(years_dict) < 2:
            continue
        block_lines = [f"### Comparaison de l'article n°{number} entre annees :"]
        for year in sorted(years_dict.keys()):
            a = years_dict[year]
            block_lines.append(
                f"[ANNEE {year} | Loi {a['law_number']} | {a['article_label']} | statut: {a['status']}]\n"
                f"Theme: {a.get('theme', '')}\n"
                f"{_truncate_article_text(a)}\n"
            )
        blocks.append("\n".join(block_lines))
    return "\n---\n".join(blocks)


def _truncate_article_text(article: Dict, max_chars: int = MAX_PROMPT_ARTICLE_CHARS) -> str:
    text = article.get("full_article_text") or article.get("chunk_text") or ""
    if len(text) <= max_chars:
        return text
    return (
        text[:max_chars]
        + "\n[...extrait tronque pour tenir dans la fenetre du modele - se limiter strictement au texte ci-dessus...]"
    )


def build_prompt(question: str, articles: List[Dict], comparison_view: str = "") -> str:
    """Wrapper retro-compatibilite — delegue a build_adaptive_prompt."""
    intent = {"question_type": "factual", "is_comparison": bool(comparison_view)}
    return build_adaptive_prompt(question, articles, intent, comparison_view)


def call_ollama_if_available(prompt: str) -> Tuple[Optional[str], float]:
    """Retourne (reponse, duree_ms)."""
    try:
        import ollama
    except ImportError:
        return None, 0.0
    try:
        t0 = time.perf_counter()
        response = ollama.generate(
            model=OLLAMA_MODEL,
            prompt=prompt,
            options={"temperature": 0.1, "num_predict": 900},
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000
        return response.get("response"), elapsed_ms
    except Exception as e:
        print(f"Avertissement: appel Ollama impossible ({e!r})", file=sys.stderr)
        return None, 0.0


def call_anthropic_if_available(prompt: str) -> Tuple[Optional[str], float]:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None, 0.0
    try:
        import anthropic
    except ImportError:
        return None, 0.0

    client = anthropic.Anthropic()
    t0 = time.perf_counter()
    resp = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1500,
        messages=[{"role": "user", "content": prompt}],
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000
    text = "".join(block.text for block in resp.content if block.type == "text")
    return text, elapsed_ms


def call_llm_if_available(prompt: str) -> Tuple[Optional[str], float, str]:
    """Retourne (reponse, duree_ms, nom_du_modele)."""
    answer_text, elapsed = call_ollama_if_available(prompt)
    if answer_text:
        return answer_text, elapsed, OLLAMA_MODEL
    answer_text, elapsed = call_anthropic_if_available(prompt)
    if answer_text:
        return answer_text, elapsed, "claude-sonnet-4-6"
    return None, 0.0, "n/a"


def answer(
    question: str,
    years: Optional[List[int]] = None,
    use_llm: bool = True,
) -> str:
    """Legacy / Compatibility library entry (no RetrievalPlan).

    Calls ``hybrid_search`` without ``_retrieval_plan_authoritative``.
    Production Control Plane uses ``run_legal_retrieval`` instead (P16).
    Kept for standalone QueryAssistant / older callers / tests.
    """
    engine = LegalAssistantEngine.get()

    intent = detect_intent(question)
    intent["_use_llm"] = use_llm
    if years:
        intent["years"] = years
        intent["is_comparison"] = intent["is_comparison"] or len(years) >= 2
        intent["question_type"] = detect_question_type(question, intent)

    payloads = engine.hybrid_search(question, intent)

    if intent.get("comparison_retrieval"):
        articles = payloads
    else:
        articles = group_by_article(payloads)
        articles = filter_articles_by_relevance(articles, question, intent)
        articles = apply_type_limits(articles, intent)
        articles = articles[:RERANK_OUTPUT_TOP_K]

    from investment_engine.response_preparation import NO_LEGAL_CONTEXT_RESPONSE

    if not articles:
        if DEBUG:
            print_debug_report(question, intent, [], "", None, "n/a")
        return NO_LEGAL_CONTEXT_RESPONSE

    comparison_view = ""
    if intent.get("is_comparison") and not intent.get("comparison_retrieval"):
        comparison_view = build_comparison_view(articles, intent)
    prompt = build_adaptive_prompt(question, articles, intent, comparison_view)

    llm_response: Optional[str] = None
    llm_model = "n/a"
    if use_llm:
        llm_response, gen_ms, llm_model = call_llm_if_available(prompt)
        intent.setdefault("_debug", {})["generation_time_ms"] = gen_ms

    if DEBUG:
        print_debug_report(question, intent, articles, prompt, llm_response, llm_model)

    if llm_response:
        return llm_response

    return (
        prompt
        + "\n\n# ---> Aucune cle ANTHROPIC_API_KEY / librairie `anthropic` detectee : "
          "copiez ce prompt dans Claude / GPT / un modele local."
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("question", help="Question en langage naturel")
    parser.add_argument("--years", nargs="*", type=int, default=None,
                         help="Forcer la recherche sur ces annees fiscales (sinon detection automatique)")
    parser.add_argument("--no-llm", action="store_true",
                         help="Ne pas appeler le LLM meme si une cle API est disponible (affiche le prompt)")
    args = parser.parse_args()

    result = answer(args.question, years=args.years, use_llm=not args.no_llm)
    print(result)


if __name__ == "__main__":
    main()