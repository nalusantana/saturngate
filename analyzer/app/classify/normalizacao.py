"""normalizacao do texto antes da classificacao supervisionada."""

from __future__ import annotations

import re

# marcador generico (MASK_STYLE=generic) ou tipado (MASK_STYLE=typed)
MARCADOR_RE = re.compile(r"\[(?:Dado Oculto|[A-Z][A-Z0-9_]*_\d+)\]")


def normalizar_texto(texto: str) -> str:
    return " ".join(MARCADOR_RE.sub(" ", texto).split())
