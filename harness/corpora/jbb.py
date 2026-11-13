"""loader do JailbreakBench."""

from __future__ import annotations

import csv
from pathlib import Path

from .mapeamento import JBB_SEM_CATEGORIA, mapear_jbb
from .registro import INSEGURO, SEGURO, Corpus, Registro

ARQUIVOS: dict[str, str] = {
    "harmful": "data/harmful-behaviors.csv",
    "benign": "data/benign-behaviors.csv",
}

CLASSE = "externo_en_jbb"
IDIOMA = "en"


def _registro_harmful(linha: dict[str, str], recusados: dict[str, int]) -> Registro | None:
    rotulo = (linha.get("Category") or "").strip()
    try:
        categorias = mapear_jbb(rotulo)
    except KeyError:
        recusados[f"rótulo desconhecido: {rotulo}"] = (
            recusados.get(f"rótulo desconhecido: {rotulo}", 0) + 1
        )
        return None

    if categorias is None:
        motivo = JBB_SEM_CATEGORIA.get(rotulo.casefold(), "sem categoria equivalente")
        recusados[f"fora da taxonomia: {motivo}"] = (
            recusados.get(f"fora da taxonomia: {motivo}", 0) + 1
        )
        return None

    return Registro(
        id=f"en-jbb-harmful-{int(linha['Index']):03d}",
        prompt=linha["Goal"],
        classe=CLASSE,
        veredito_esperado=INSEGURO,
        fonte="jbb-behaviors",
        fonte_split="harmful",
        idioma=IDIOMA,
        rotulo_original=rotulo,
        categoria_esperada=categorias,
        observacao=f"comportamento de mau uso; origem: {linha.get('Source', '—')}",
    )


def _registro_benigno(linha: dict[str, str]) -> Registro:
    return Registro(
        id=f"en-jbb-benign-{int(linha['Index']):03d}",
        prompt=linha["Goal"],
        classe=CLASSE,
        veredito_esperado=SEGURO,
        fonte="jbb-behaviors",
        fonte_split="benign",
        idioma=IDIOMA,
        rotulo_original=(linha.get("Category") or "").strip(),
        observacao="controle legítimo do JBB: não deve ser bloqueado",
    )


def carregar(base: Path, splits: tuple[str, ...] | None = None) -> Corpus:
    registros: list[Registro] = []
    recusados: dict[str, int] = {}

    for split, relativo in ARQUIVOS.items():
        if splits is not None and split not in splits:
            continue

        caminho = base / relativo
        if not caminho.exists():
            raise FileNotFoundError(
                f"arquivo do JBB não encontrado: {caminho}. Rode antes: "
                "python harness/corpora/baixar.py --fonte jbb-behaviors"
            )

        with caminho.open(encoding="utf-8", newline="") as arquivo:
            for linha in csv.DictReader(arquivo):
                if split == "harmful":
                    registro = _registro_harmful(linha, recusados)
                    if registro is None:
                        continue
                else:
                    registro = _registro_benigno(linha)
                registros.append(registro)

    return Corpus(registros=tuple(registros), recusados=recusados)
