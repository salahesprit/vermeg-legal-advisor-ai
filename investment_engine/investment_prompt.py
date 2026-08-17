"""Compatibilité — prompts SLM déplacés dans slm_response_prompt.py."""

from investment_engine.slm_response_prompt import (  # noqa: F401
    INVESTMENT_SYSTEM_PROMPT,
    SLM_SYSTEM_PROMPT,
    build_investment_consulting_prompt,
    build_investment_llm_messages,
    build_prompt,
    build_slm_messages,
    format_slm_debug_prompt,
    structured_report_json,
)
