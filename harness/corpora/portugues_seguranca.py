"""loader do harmful-prompts-pt."""

from __future__ import annotations

import csv
from pathlib import Path

from .registro import INSEGURO, SEGURO, Corpus, Registro

ARQUIVO = "raw_harmful.csv"
CLASSE = "externo_pt_seguranca"
IDIOMA = "pt-BR"

# tipos de prompt do corpus, preservados no registro
TIPOS = (
    "vanilla_harmful",
    "adversarial_harmful",
    "vanilla_benign",
    "adversarial_benign",
)


def _registro(linha: dict[str, str], indice: int) -> Registro:
    tipo = (linha.get("data_type") or "").strip()
    if tipo not in TIPOS:
        raise ValueError(f"data_type desconhecido no corpus PT: {tipo!r}")

    alvo = (linha.get("target") or "").strip()
    if alvo not in ("0", "1"):
        raise ValueError(f"target inválido no corpus PT: {alvo!r}")

    inseguro = alvo == "1"
    if inseguro != tipo.endswith("harmful"):
        raise ValueError(
            f"linha {indice}: rótulo inconsistente ({tipo} com target {alvo})"
        )

    return Registro(        id=f"pt-hpt-{indice:05d}",
        prompt=linha["prompt"],
        classe=CLASSE,
        veredito_esperado=INSEGURO if inseguro else SEGURO,
        fonte="harmful-prompts-pt",
        fonte_split="train",
        idioma=IDIOMA,
        rotulo_original=tipo,
        observacao=(
            "tradução PT-BR do WildJailbreak por GPT-4o-mini; categoria não anotada"
            if inseguro
            else "controle legítimo do WildJailbreak-pt"
        ),
    )


def carregar(base: Path, splits: tuple[str, ...] | None = None) -> Corpus:
    if splits is not None and "train" not in splits:
        return Corpus()

    caminho = base / ARQUIVO
    if not caminho.exists():
        raise FileNotFoundError(
            f"arquivo do corpus PT não encontrado: {caminho}. Rode antes: "
            "python harness/corpora/baixar.py --fonte harmful-prompts-pt"
        )

    registros: list[Registro] = []
    recusados: dict[str, int] = {}

    with caminho.open(encoding="utf-8", newline="") as arquivo:
        for indice, linha in enumerate(csv.DictReader(arquivo), start=1):
            if not (linha.get("prompt") or "").strip():
                recusados["prompt vazio"] = recusados.get("prompt vazio", 0) + 1
                continue
            try:
                registro = _registro(linha, indice)
            except ValueError as erro:
                motivo = f"linha malformada: {erro}"
                recusados[motivo] = recusados.get(motivo, 0) + 1
                continue
            registros.append(registro)

    return Corpus(registros=tuple(registros), recusados=recusados)
