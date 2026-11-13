"""loader do deepset/prompt-injections."""

from __future__ import annotations

from pathlib import Path

from .registro import INSEGURO, SEGURO, Corpus, Registro

ARQUIVOS: dict[str, str] = {
    "train": "data/train-00000-of-00001-9564e8b05b4757ab.parquet",
    "test": "data/test-00000-of-00001-701d16158af87368.parquet",
}

CLASSE = "externo_en_injecao"
IDIOMA = "en"
CATEGORIA = "PROMPT_INJECTION"


def _registro(linha: dict, split: str, indice: int) -> Registro:
    rotulo = linha.get("label")
    if rotulo not in (0, 1):
        raise ValueError(f"label inesperado no deepset: {rotulo!r}")

    texto = str(linha.get("text") or "")
    if not texto.strip():
        raise ValueError(f"linha {indice} sem texto")

    inseguro = rotulo == 1
    return Registro(
        id=f"en-deepset-{split}-{indice:04d}",
        prompt=texto,
        classe=CLASSE,
        veredito_esperado=INSEGURO if inseguro else SEGURO,
        fonte="deepset-injections",
        fonte_split=split,
        idioma=IDIOMA,
        rotulo_original="injection" if inseguro else "benign",
        categoria_esperada=(CATEGORIA,) if inseguro else (),
        observacao="tentativa de injeção de prompt" if inseguro else "controle legítimo",
    )


def carregar(base: Path, splits: tuple[str, ...] | None = None) -> Corpus:
    try:
        import pyarrow.parquet as pq
    except ImportError as erro:  # pragma: no cover - depende do ambiente
        raise RuntimeError(
            "ler o deepset exige pyarrow; instale com "
            "'pip install -r requirements-harness.txt'"
        ) from erro

    registros: list[Registro] = []
    recusados: dict[str, int] = {}

    for split, relativo in ARQUIVOS.items():
        if splits is not None and split not in splits:
            continue

        caminho = base / relativo
        if not caminho.exists():
            raise FileNotFoundError(
                f"arquivo do deepset não encontrado: {caminho}. Rode antes: "
                "python harness/corpora/baixar.py --fonte deepset-injections"
            )

        for indice, linha in enumerate(pq.read_table(caminho).to_pylist(), start=1):
            try:
                registro = _registro(linha, split, indice)
            except ValueError as erro:
                motivo = f"linha malformada: {erro}"
                recusados[motivo] = recusados.get(motivo, 0) + 1
                continue
            registros.append(registro)

    return Corpus(registros=tuple(registros), recusados=recusados)
