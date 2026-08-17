"""Sélection automatique du device PyTorch (CUDA > CPU).

Variable d'environnement optionnelle :
  TORCH_DEVICE=cuda   — force le GPU NVIDIA
  TORCH_DEVICE=cpu    — force le CPU
"""

from __future__ import annotations

import os
from typing import Dict

import torch

_DEVICE: str | None = None


def resolve_torch_device() -> str:
    """Retourne 'cuda' si disponible (ou forcé), sinon 'cpu'."""
    global _DEVICE
    if _DEVICE is not None:
        return _DEVICE

    forced = (os.environ.get("TORCH_DEVICE") or "").strip().lower()
    if forced in ("cuda", "gpu"):
        if not torch.cuda.is_available():
            raise RuntimeError(
                "TORCH_DEVICE=cuda demandé mais PyTorch ne voit pas de GPU. "
                "Installez PyTorch CUDA : "
                "pip install torch --index-url https://download.pytorch.org/whl/cu126"
            )
        _DEVICE = "cuda"
        return _DEVICE
    if forced == "cpu":
        _DEVICE = "cpu"
        return _DEVICE

    _DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
    return _DEVICE


def move_batch_to_device(batch: Dict, device: str) -> Dict:
    """Envoie les tenseurs d'un batch tokenizer sur le device cible."""
    return {k: v.to(device) if hasattr(v, "to") else v for k, v in batch.items()}


def device_summary() -> str:
    """Résumé lisible pour les logs de démarrage."""
    device = resolve_torch_device()
    if device == "cuda":
        name = torch.cuda.get_device_name(0)
        return f"cuda ({name})"
    return "cpu"
