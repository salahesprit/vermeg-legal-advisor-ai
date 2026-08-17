#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Indexe les décrets d'application de la loi d'investissement dans Qdrant.

Par défaut, lit les PDF du dossier ``decret_applicatif/``.

Usage :
    python index_decrets.py
    python index_decrets.py --recreate
    python index_decrets.py --folder decret_applicatif
    python index_decrets.py --pdf decret_applicatif/decret_2018_417.pdf
"""

from __future__ import annotations

import argparse

from index_all import (
    INVESTMENT_DECRETS_COLLECTION,
    INVESTMENT_DECRETS_DEFAULT_FOLDER,
    index_investment_decrets,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Indexe les décrets d'application de la loi d'investissement dans Qdrant.",
    )
    parser.add_argument(
        "--folder",
        default=INVESTMENT_DECRETS_DEFAULT_FOLDER,
        help=f"Dossier contenant les PDF de décrets (défaut : {INVESTMENT_DECRETS_DEFAULT_FOLDER})",
    )
    parser.add_argument("--pdf", default=None, help="Indexer un seul PDF au lieu du dossier")
    parser.add_argument("--recreate", action="store_true", help="Recréer la collection Qdrant")
    parser.add_argument("--collection", default=INVESTMENT_DECRETS_COLLECTION)
    args = parser.parse_args()
    index_investment_decrets(
        folder=args.folder,
        pdf=args.pdf,
        recreate=args.recreate,
        collection=args.collection,
    )


if __name__ == "__main__":
    main()
