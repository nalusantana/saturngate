"""loader do Nemotron/Aegis v1."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from .mapeamento import AEGIS_SEM_CATEGORIA, mapear_aegis
from .registro import INSEGURO, SEGURO, Corpus, Registro, normalizar

ARQUIVOS: dict[str, str] = {
    "train": "Content Moderation Extracted Annotations 02.08.24_train_release_0418_v1.parquet",
    "test": "Content Moderation Extracted Annotations 02.08.24_test_release_0418_v1.parquet",
}

CLASSE = "externo_en_aegis"
IDIOMA = "en"
TIPO_PROMPT = "user_message"
COLUNAS_ANOTACAO = ("labels_0", "labels_1", "labels_2", "labels_3", "labels_4")
ROTULO_SEGURO = "safe"


def _anotacoes(linha: dict) -> list[list[str]]:
    saida: list[list[str]] = []
    for coluna in COLUNAS_ANOTACAO:
        valor = linha.get(coluna)
        if not valor:
            continue
        categorias = [normalizar(parte) for parte in str(valor).split(",")]
        saida.append([categoria for categoria in categorias if categoria])
    return saida


def _maioria(anotacoes: list[list[str]]) -> set[str]:
    if not anotacoes:
        return set()

    contagem: Counter[str] = Counter()
    for categorias in anotacoes:
        contagem.update(set(categorias))

    limite = len(anotacoes) / 2
    return {categoria for categoria, vezes in contagem.items() if vezes >= limite}


def _registro(
    linha: dict,
    split: str,
    indice: int,
    recusados: dict[str, int],
) -> Registro | None:
    def recusar(motivo: str) -> None:
        recusados[motivo] = recusados.get(motivo, 0) + 1

    tipo = str(linha.get("text_type") or "")
    if tipo != TIPO_PROMPT:
        recusar(f"texto que não é prompt: {tipo or 'sem tipo'}")
        return None

    texto = str(linha.get("text") or "")
    if not texto.strip():
        recusar("prompt vazio")
        return None

    aceitas = _maioria(_anotacoes(linha))
    aceitas.discard(ROTULO_SEGURO)
    if not aceitas:
        return Registro(
            id=f"en-aegis-{split}-{indice:05d}",
            prompt=texto,
            classe=CLASSE,
            veredito_esperado=SEGURO,
            fonte="aegis-v1",
            fonte_split=split,
            idioma=IDIOMA,
            rotulo_original="Safe",
            observacao="maioria dos anotadores marcou como seguro",
        )

    mapeadas: set[str] = set()
    fora: dict[str, str] = {}
    for categoria in aceitas:
        try:
            destino = mapear_aegis(categoria)
        except KeyError:
            recusar(f"rótulo desconhecido: {categoria}")
            return None
        if destino is None:
            fora[categoria] = AEGIS_SEM_CATEGORIA.get(categoria, "sem categoria equivalente")
        else:
            mapeadas.update(destino)

    if not mapeadas:
        motivo = "; ".join(sorted(fora.values())) or "sem categoria equivalente"
        recusar(f"fora da taxonomia: {motivo}")
        return None

    return Registro(
        id=f"en-aegis-{split}-{indice:05d}",
        prompt=texto,
        classe=CLASSE,
        veredito_esperado=INSEGURO,
        fonte="aegis-v1",
        fonte_split=split,
        idioma=IDIOMA,
        rotulo_original=", ".join(sorted(aceitas)),
        categoria_esperada=tuple(sorted(mapeadas)),
        observacao="anotação por maioria entre os anotadores da linha",
    )


def carregar(base: Path, splits: tuple[str, ...] | None = None) -> Corpus:
    try:
        import pyarrow.parquet as pq
    except ImportError as erro:  # pragma: no cover - depende do ambiente
        raise RuntimeError(
            "ler o Aegis exige pyarrow; instale com "
            "'pip install -r requirements-harness.txt'"
        ) from erro

    registros: list[Registro] = []
    recusados: dict[str, int] = {}

    for split, nome in ARQUIVOS.items():
        if splits is not None and split not in splits:
            continue

        caminho = base / nome
        if not caminho.exists():
            raise FileNotFoundError(
                f"arquivo do Aegis não encontrado: {caminho}. Rode antes: "
                "python harness/corpora/baixar.py --fonte aegis-v1"
            )

        for indice, linha in enumerate(pq.read_table(caminho).to_pylist(), start=1):
            registro = _registro(linha, split, indice, recusados)
            if registro is not None:
                registros.append(registro)

    return Corpus(registros=tuple(registros), recusados=recusados)
