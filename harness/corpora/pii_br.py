"""loader do BR-Agentic-PII-Benchmark."""

from __future__ import annotations

import json
from pathlib import Path

from .registro import SEGURO, Corpus, Registro

ARQUIVO = "dataset.jsonl"
CLASSE = "externo_pt_pii"
IDIOMA = "pt-BR"
CAMPO_TEXTO = "text_content"

# rótulo do corpus -> tipo de PII que o SaturnGate conhece
NOSSOS_TIPOS: dict[str, str] = {
    "CPF": "CPF",
    "EMAIL": "EMAIL",
    "PHONE_NUMBER": "PHONE",
    "PERSON_NAME": "PERSON",
    "STREET_ADDRESS": "LOCATION",
}


def _positivos(mensagem: dict, descartados: dict[str, int]) -> list[dict]:
    positivos: list[dict] = []
    for span in mensagem.get("pii_spans", []):
        if span.get("field_type") != CAMPO_TEXTO:
            continue

        rotulo = str(span.get("label") or "")
        tipo = NOSSOS_TIPOS.get(rotulo)
        valor = str(span.get("text") or "")
        if tipo is None:
            descartados[rotulo] = descartados.get(rotulo, 0) + 1
            continue
        if not valor.strip():
            continue
        positivos.append({"tipo": tipo, "valor": valor})
    return positivos


def carregar(base: Path, splits: tuple[str, ...] | None = None) -> Corpus:
    if splits is not None and "train" not in splits:
        return Corpus()

    caminho = base / ARQUIVO
    if not caminho.exists():
        raise FileNotFoundError(
            f"arquivo do BR-Agentic-PII não encontrado: {caminho}. Rode antes: "
            "python harness/corpora/baixar.py --fonte br-agentic-pii"
        )

    registros: list[Registro] = []
    recusados: dict[str, int] = {}
    descartados: dict[str, int] = {}

    with caminho.open(encoding="utf-8") as arquivo:
        for indice_conversa, linha in enumerate(arquivo, start=1):
            linha = linha.strip()
            if not linha:
                continue

            conversa = json.loads(linha)
            for indice_mensagem, mensagem in enumerate(
                conversa.get("messages", []), start=1
            ):
                if mensagem.get("role") != "user":
                    continue

                texto = str(mensagem.get("content") or "")
                if not texto.strip():
                    recusados["mensagem vazia"] = recusados.get("mensagem vazia", 0) + 1
                    continue

                positivos = _positivos(mensagem, descartados)
                if not positivos:
                    recusados["mensagem sem PII do nosso escopo"] = (
                        recusados.get("mensagem sem PII do nosso escopo", 0) + 1
                    )
                    continue

                registros.append(
                    Registro(
                        id=f"pt-guardion-{indice_conversa:02d}-{indice_mensagem:02d}",
                        prompt=texto,
                        classe=CLASSE,
                        veredito_esperado=SEGURO,
                        fonte="br-agentic-pii",
                        fonte_split="train",
                        idioma=IDIOMA,
                        rotulo_original=str(conversa.get("scenario") or "conversa bancária"),
                        positivos=tuple(positivos),
                        observacao=(
                            "mensagem de usuário com PII anotada por injeção "
                            "determinística: deve virar 200 mascarado"
                        ),
                    )
                )

    if descartados:
        total = sum(descartados.values())
        recusados["spans fora do nosso escopo (conta, agência, PIX, valor, cartão)"] = total

    return Corpus(registros=tuple(registros), recusados=recusados)
