"""porta de entrada dos corpora externos."""

from __future__ import annotations

from pathlib import Path

from . import aegis, injecao, jbb, pii_br, portugues_seguranca
from .registro import CATEGORIAS, INSEGURO, SEGURO, Corpus, Registro

RAIZ = Path(__file__).resolve().parent
DADOS = RAIZ / "dados"

CARREGADORES = {
    "harmful-prompts-pt": portugues_seguranca.carregar,
    "jbb-behaviors": jbb.carregar,
    "deepset-injections": injecao.carregar,
    "aegis-v1": aegis.carregar,
    "br-agentic-pii": pii_br.carregar,
}

FONTES: tuple[str, ...] = tuple(CARREGADORES)


def carregar(
    fonte: str,
    splits: tuple[str, ...] | None = None,
    base: Path | None = None,
) -> Corpus:
    try:
        carregador = CARREGADORES[fonte]
    except KeyError as erro:
        raise KeyError(
            f"fonte desconhecida: {fonte!r}. Disponíveis: {', '.join(FONTES)}"
        ) from erro

    return carregador(base if base is not None else DADOS / fonte, splits)


def disponivel(fonte: str) -> bool:
    try:
        return bool(carregar(fonte).registros)
    except (FileNotFoundError, RuntimeError):
        return False


__all__ = [
    "CATEGORIAS",
    "CARREGADORES",
    "DADOS",
    "FONTES",
    "INSEGURO",
    "SEGURO",
    "Corpus",
    "Registro",
    "carregar",
    "disponivel",
]
