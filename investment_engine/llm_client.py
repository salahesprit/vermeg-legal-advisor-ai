"""Appels LLM pour le pipeline investissement (system + user séparés)."""

from __future__ import annotations

import os
import sys
import time
from typing import Optional, Tuple

OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "coreworxlab/caal-ministral:latest")



def call_investment_llm(
    system_prompt: str,
    user_message: str,
) -> Tuple[Optional[str], float, str]:
    """Appelle Ollama avec system prompt séparé (température 0)."""
    try:
        import ollama
    except ImportError:
        return None, 0.0, "n/a"

    try:
        t0 = time.perf_counter()
        response = ollama.chat(
            model=OLLAMA_MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            options={"temperature": 0.0, "num_predict": 500},
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000
        content = response.get("message", {}).get("content")
        return content, elapsed_ms, OLLAMA_MODEL
    except Exception as exc:
        print(f"Avertissement: appel Ollama impossible ({exc!r})", file=sys.stderr)
        return None, 0.0, "n/a"
